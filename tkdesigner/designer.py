from copy import copy
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4

from jinja2 import Template

from tkdesigner.figma.custom_elements import RasterElement
from tkdesigner.figma.endpoints import FigmaAPIError, Files
from tkdesigner.figma.frame import Frame, IMAGE_PREFIXES, renderable_elements
from tkdesigner.template import CLASS_TEMPLATE, PAGES_TEMPLATE, TEMPLATE
from tkdesigner.utils import download_images


FRAME_NODE_TYPES = {"FRAME", "COMPONENT", "COMPONENT_SET", "INSTANCE"}
FRAME_CONTAINER_TYPES = {"CANVAS", "SECTION", "GROUP", "DOCUMENT"}
MAX_REPORTED_LAYERS = 20


def check_exports(layers, urls):
    """Report every required layer Figma couldn't export, since each rerun spends API quota."""
    missing = [
        f"{kind.__name__} `{child['id']}`"
        for group in layers for child, kind in group
        if kind in IMAGE_PREFIXES and kind is not RasterElement and urls[child["id"]] is None
    ]
    if missing:
        names = ", ".join(missing[:MAX_REPORTED_LAYERS])
        extra = len(missing) - MAX_REPORTED_LAYERS
        more = f" and {extra} more" if extra > 0 else ""
        raise FigmaAPIError(f"Figma could not export image data for {names}{more}.")


class Designer:
    def __init__(
        self,
        token,
        file_key,
        output_path: Path,
        *,
        node_id=None,
        template_style="script",
        theme="",
    ):
        self.output_path = output_path
        self.figma_file = Files(token, file_key)
        self.file_data = self.figma_file.get_file(node_id)
        self.node_id = node_id
        self.template_style = template_style
        self.theme = theme

    def to_code(self) -> list:
        """Return generated code for each frame."""
        frame_nodes = self._target_frame_nodes()

        if not frame_nodes:
            raise RuntimeError(
                "No Figma frames were found. Select a frame in Figma, copy "
                "its URL, and make sure the frame is not empty.")

        layers = [list(renderable_elements(node.get("children"))) for node in frame_nodes]
        if not any(layers):
            raise RuntimeError("No visible layers were found. Check the selected frames and layer visibility.")
        ids = [child["id"] for group in layers for child, kind in group if kind in IMAGE_PREFIXES]
        urls = self.figma_file.get_images(ids, version=self.file_data.get("version")) if ids else {}
        check_exports(layers, urls)
        downloads = []
        frames = [
            Frame(node, self.figma_file, self.output_path, index,
                  theme=self.theme, layers=layers[index], image_urls=urls, downloads=downloads)
            for index, node in enumerate(frame_nodes)
        ]
        download_images(downloads)

        if self.template_style == "pages":
            return [self._to_pages_code(frames)]

        template = CLASS_TEMPLATE if self.template_style == "class" else TEMPLATE
        return [frame.to_code(template) for frame in frames]

    def _to_pages_code(self, frames):
        return Template(PAGES_TEMPLATE).render(
            pages=frames,
            window=frames[0],
            assets_path="assets",
            theme=self.theme,
        )

    def _target_frame_nodes(self):
        document = self.file_data.get("document", {})

        if self.node_id:
            selected_node = self._find_node(document, self.node_id)
            if selected_node is None:
                raise RuntimeError(
                    f"Node `{self.node_id}` was not found in the Figma file.")
            selected_frames = list(self._collect_frame_nodes(selected_node))
            if selected_frames:
                return selected_frames
            raise RuntimeError(
                f"Selected node `{self.node_id}` has no visible, non-empty frames. "
                "Select a frame or page and copy its link.")

        return list(self._collect_frame_nodes(document))

    def _collect_frame_nodes(self, node):
        if not node.get("visible", True) or node.get("opacity") == 0:
            return
        node_type = node.get("type")
        if self._is_frame_node(node):
            yield node
            return
        if node_type not in FRAME_CONTAINER_TYPES and node_type is not None:
            return
        for child in node.get("children", []) or []:
            yield from self._collect_frame_nodes(child)

    def _find_node(self, node, node_id):
        if node.get("id") == node_id:
            return node
        for child in node.get("children", []) or []:
            result = self._find_node(child, node_id)
            if result is not None:
                return result
        return None

    def _is_frame_node(self, node):
        return bool(node.get("absoluteBoundingBox")) and node.get("type") in FRAME_NODE_TYPES and bool(node.get("children"))

    def design(self, *, clean=False):
        """Generate and syntax-check the complete build before replacing prior output."""
        output = self.output_path
        if output.is_symlink() or (output.exists() and not output.is_dir()):
            raise RuntimeError(f"Choose a regular output directory. Cannot write to {output}.")
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output.parent, prefix=".tkdesigner-") as temp:
            staged = copy(self)
            staged.output_path = Path(temp) / "build"
            staged.output_path.mkdir()
            for index, code in enumerate(staged.to_code()):
                filename = "gui.py" if index == 0 else f"gui{index}.py"
                compile(code, filename, "exec")
                (staged.output_path / filename).write_text(code, encoding="utf-8")

            if not output.exists():
                staged.output_path.rename(output)
            elif clean:
                self._replace_build(staged.output_path)
            else:
                # Library callers may keep unrelated files alongside generated code.
                for path in staged.output_path.rglob("*"):
                    target = output / path.relative_to(staged.output_path)
                    if target.is_symlink():
                        raise RuntimeError(f"Refusing to overwrite symbolic link `{target}`.")
                shutil.copytree(staged.output_path, output, dirs_exist_ok=True)

    def _replace_build(self, staged):
        output = self.output_path
        backup = output.with_name(f".tkdesigner-backup-{uuid4().hex}")
        try:
            output.rename(backup)
        except OSError as exc:
            # Windows cannot rename a folder that is in use. Keep the finished build.
            saved = output.with_name(f"{output.name}-{uuid4().hex[:8]}")
            staged.rename(saved)
            raise RuntimeError(
                f"Could not replace `{output}`: {exc.strerror or exc}. "
                f"The new build was saved to `{saved}`.") from exc
        try:
            staged.rename(output)
        except BaseException:
            backup.rename(output)
            raise
        shutil.rmtree(backup)
