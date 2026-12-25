import logging
from collections import Counter
from math import isfinite

from jinja2 import Template

from ..constants import ASSETS_PATH
from ..utils import download_images, paint_to_hex
from .custom_elements import (
    Button, ButtonHover, CheckButton, ComboBox, Image, ListBox, RadioButton,
    RasterElement, Table, TabView, Text, TextEntry, ToggleButton,
)
from .endpoints import FigmaAPIError
from .node import Node
from .vector_elements import Line, Rectangle, UnknownElement


NAMED_ELEMENTS = {
    "button": Button,
    "buttonhover": ButtonHover,
    "textbox": TextEntry,
    "textarea": TextEntry,
    "image": Image,
    "rectangle": Rectangle,
    "line": Line,
    "checkbox": CheckButton,
    "checkbutton": CheckButton,
    "radiobutton": RadioButton,
    "radio": RadioButton,
    "combobox": ComboBox,
    "listbox": ListBox,
    "toggle": ToggleButton,
    "togglebutton": ToggleButton,
    "table": Table,
    "tabview": TabView,
    "tabs": TabView,
    "notebook": TabView,
}
SHAPES = {"rectangle": Rectangle, "line": Line, "text": Text}
CONTAINERS = {"frame", "group", "section", "component", "component_set", "instance"}
IMAGE_PREFIXES = {
    Button: "button", ButtonHover: "button_hover", TextEntry: "entry",
    Image: "image", RasterElement: "element",
}


def validate_bounds(node):
    box = node["absoluteBoundingBox"]
    if not isinstance(box, dict) or not all(
        isinstance(box.get(key), (int, float)) and isfinite(box[key])
        for key in ("x", "y", "width", "height")
    ):
        raise FigmaAPIError(f"Invalid dimensions for layer `{node.get('id')}`.")


def renderable_elements(children):
    """Use the same layer classification for export planning and rendering."""
    for child in children or []:
        if not child.get("visible", True) or child.get("opacity") == 0:
            continue
        name = child.get("name", "").strip().lower()
        node_type = child.get("type", "").lower()
        kind = NAMED_ELEMENTS.get(name) or SHAPES.get(node_type)
        if kind is None and node_type in CONTAINERS and child.get("children"):
            yield from renderable_elements(child["children"])
            continue
        if not child.get("absoluteBoundingBox"):
            continue
        validate_bounds(child)
        if kind is Rectangle and any(
            p.get("visible", True) and p.get("type") != "SOLID" for p in child.get("fills") or []
        ):
            kind = RasterElement
        yield child, kind or RasterElement


class Frame(Node):
    def __init__(self, node, figma_file, output_path, frameCount=0, *, theme="", layers=None, image_urls=None,
                 downloads=None):
        """Download images before returning, or only add them to the caller's `downloads` list if given."""
        super().__init__(node)
        validate_bounds(node)
        self.width, self.height = self.size()
        self.bg_color = self.color()
        self.figma_file = figma_file
        self.counter = Counter()
        self.hover_targets = {}
        self.theme = theme
        self.output_path = output_path
        self.assets_path = output_path / ASSETS_PATH / f"frame{frameCount}"
        self.assets_path.mkdir(parents=True, exist_ok=True)
        self.assets_rel_path = self.assets_path.relative_to(output_path).as_posix()
        self.class_name = f"Page{frameCount}"

        if layers is None:
            layers = list(renderable_elements(node.get("children")))
        if image_urls is None:
            ids = [child["id"] for child, kind in layers if kind in IMAGE_PREFIXES]
            image_urls = figma_file.get_images(ids) if ids else {}

        self.downloads = [] if downloads is None else downloads
        # Hover handlers must be emitted after their buttons even in reverse layer order.
        self.elements = [
            self.create_element(child, kind, image_urls)
            for child, kind in sorted(layers, key=lambda layer: layer[1] is ButtonHover)
        ]
        if downloads is None:
            download_images(self.downloads)

    @property
    def children(self):
        return self.node.get("children")

    def size(self):
        box = self.node["absoluteBoundingBox"]
        return max(1, round(box["width"])), max(1, round(box["height"]))

    def color(self):
        return paint_to_hex(self.node.get("fills"))

    def create_element(self, element, kind, image_urls):
        if kind in (Rectangle, Line, Text):
            return kind(element, self)

        self.counter[kind] += 1
        index = str(self.counter[kind])
        if kind not in IMAGE_PREFIXES:
            return kind(element, self, id_=index)

        item_id = element["id"]
        url = image_urls[item_id]
        if url is None:
            if kind is RasterElement:
                logging.warning("Figma could not render %s. Using a black rectangle.", item_id)
                return UnknownElement(element, self)
            raise FigmaAPIError(f"Figma could not export image data for {kind.__name__} `{item_id}`.")

        filename = f"{IMAGE_PREFIXES[kind]}_{index}.png"
        bbox = element["absoluteBoundingBox"]
        self.downloads.append((url, self.assets_path / filename, (bbox["width"], bbox["height"])))
        if kind is ButtonHover:
            return kind(element, self, filename)
        return kind(element, self, filename, id_=index)

    def to_code(self, template):
        return Template(template).render(
            window=self,
            elements=self.elements,
            assets_path=self.assets_rel_path,
            theme=self.theme,
        )


class Group(Frame):
    pass


class Component(Frame):
    pass


class ComponentSet(Frame):
    pass


class Instance(Frame):
    @property
    def component_id(self) -> str:
        return self.node.get("componentId")
