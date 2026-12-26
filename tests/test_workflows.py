"""End-to-end generation with a simulated Figma service and real Tk widgets."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
import sys

import pytest

from tkdesigner import cli
from tkdesigner.designer import Designer
from tkdesigner.figma.endpoints import FigmaAPIError


def layer(item_id, name, kind="RECTANGLE", **extra):
    return {
        "id": item_id, "name": name, "type": kind,
        "absoluteBoundingBox": {"x": 10, "y": 10, "width": 80, "height": 20},
        **extra,
    }


def document(*groups):
    frames = [
        {
            "id": f"1:{i}", "type": "FRAME", "children": children,
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 300 + i * 80, "height": 240 + i * 20},
        }
        for i, children in enumerate(groups)
    ]
    return {"version": "987", "document": {"children": [{"type": "CANVAS", "children": frames}]}}


def test_cross_frame_exports(figma, tmp_path, monkeypatch):
    data = document([
        layer("2:1", "Photo", fills=[{"type": "IMAGE"}]),
        layer("2:2", "Button", visible=False),
        layer("2:3", "logo", "VECTOR", opacity=0),
        layer("2:4", "Box", absoluteBoundingBox=None),
        layer("2:5", "CheckBox"),
    ], [
        layer("3:1", "Group", "GROUP", children=[
            layer("3:2", "Button"),
            layer("3:3", "Star", "STAR"),
            layer("3:4", " TextArea "),
        ]),
    ])
    images = {"2:1": "https://cdn.example/1", "3:2": "https://cdn.example/2",
              "3:3": None, "3:4": "https://cdn.example/3"}
    calls = figma((200, data, {}), (200, {"images": images}, {}), *[(200, figma.png, {})] * 3)
    monkeypatch.setenv("FIGMA_TOKEN", "example")
    monkeypatch.setattr(sys, "argv", ["tkdesigner", "ABC", "-o", str(tmp_path)])
    cli.main()
    assert len(calls) == 5
    assert calls[1][0] == "https://api.figma.com/v1/images/ABC"
    assert calls[1][1]["params"] == {"ids": "2:1,3:2,3:3,3:4", "scale": 2, "format": "png", "version": "987"}
    assert all("headers" not in kwargs for _, kwargs in calls[2:])
    build = tmp_path / "build"
    assert (build / "assets/frame0/element_1.png").exists()
    assert (build / "assets/frame1/button_1.png").exists()
    assert (build / "assets/frame1/entry_1.png").exists()
    assert "Checkbutton(" in (build / "gui.py").read_text()
    code = (build / "gui1.py").read_text()
    assert "entry_1 = Text(" in code
    assert 'fill="#000000"' in code


@pytest.mark.parametrize("style", ["script", "class", "pages"])
def test_escaped_strings_and_hidden_layers(figma, tmp_path, style):
    data = document([layer("2:1", "Button", visible=False)], [
        layer("3:1", "Title", "TEXT", style={"fontFamily": 'A"B\\C'}, characters='Hi "there"\n世界'),
    ])
    calls = figma((200, data, {}))
    designer = Designer("token", "key", tmp_path / "build", template_style=style, theme='x"\nprint(1)')
    designer.design()
    assert len(calls) == 1
    code = "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "build").glob("*.py"))
    assert 'A\\"B\\\\C' in code
    assert '\nprint(1)' not in code


@pytest.mark.parametrize("failure", ["rate", "missing", "download", "syntax", "rename"])
def test_previous_build_survives_failures(figma, tmp_path, monkeypatch, failure):
    output = tmp_path / "build"
    output.mkdir()
    (output / "gui.py").write_text("original")
    data = document([layer("2:1", "Button")])
    url = None if failure == "missing" else "https://cdn.example/1"
    export = (429, {}, {}) if failure == "rate" else (200, {"images": {"2:1": url}}, {})
    figma((200, data, {}), export, (200, b"corrupt" if failure == "download" else figma.png, {}))
    designer = Designer("token", "key", output)
    if failure == "syntax":
        monkeypatch.setattr(designer, "to_code", lambda: ["invalid("])
    if failure == "rename":
        original = Path.rename

        def fail_swap(path, target):
            if path.name == "build" and target == output:
                raise OSError("failed swap")
            return original(path, target)

        monkeypatch.setattr(Path, "rename", fail_swap)
    errors = {"rate": FigmaAPIError, "missing": FigmaAPIError, "download": RuntimeError,
              "syntax": SyntaxError, "rename": OSError}
    with pytest.raises(errors[failure]):
        designer.design(clean=True)
    assert list(tmp_path.iterdir()) == [output]
    assert list(output.iterdir()) == [output / "gui.py"]
    assert (output / "gui.py").read_text() == "original"


@pytest.fixture(scope="module")
def tk():
    tkinter = pytest.importorskip("tkinter")
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        pytest.skip("Tk requires a display")
    return tkinter


@pytest.mark.parametrize("style", ["script", "class", "pages"])
def test_generated_widgets(tk, figma, tmp_path, style):
    children = [layer(f"2:{i}", name) for i, name in enumerate([
        "ButtonHover", "Button", "TextBox", "Image", "Radio", "RadioButton",
        "CheckBox", "Toggle", "TabView", "Table", "ComboBox", "ListBox",
    ])]
    images = {f"2:{i}": f"https://cdn.example/{i}" for i in range(4)}
    data = document(children, [layer("3:1", "Title", "TEXT", characters="Page 2")])
    figma((200, data, {}), (200, {"images": images}, {}), *[(200, figma.png, {})] * 4)
    build = tmp_path / "build"
    Designer("token", "key", build, template_style=style, theme="clam").design()
    script = Path(__file__).with_name("check_app.py")
    subprocess.run([sys.executable, str(script), str(build), style], check=True, timeout=20)


def test_desktop_generation(tk, figma, tmp_path, monkeypatch):
    from gui import gui
    messages = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda title, text: messages.append(title))
    monkeypatch.setattr(gui.filedialog, "askdirectory", lambda **kwargs: "")
    figma((200, document([layer("2:1", "Rectangle")]), {}))
    with ThreadPoolExecutor(1) as executor:
        window = gui.DesignerWindow(executor)
        window.withdraw()

        def on_success(title, text):
            messages.append(title)
            window.quit()

        monkeypatch.setattr(gui.messagebox, "showinfo", on_success)
        try:
            assert window.token_entry["show"] == "*"
            window.token_entry.insert(0, "token")
            window.url_entry.insert(0, "ABC")
            window.path_entry.insert(0, str(tmp_path))
            window.select_path()
            assert window.path_entry.get() == str(tmp_path)
            (tmp_path / "build").touch()
            window.start_generation()
            assert messages == ["Invalid input"]
            (tmp_path / "build").unlink()
            window.generate_btn.invoke()
            assert window.generate_btn["state"] == "disabled"
            timeout = window.after(5000, window.quit)
            window.mainloop()
            window.after_cancel(timeout)
            assert messages == ["Invalid input", "Success"]
            assert window.generate_btn["state"] == "normal"
            assert (tmp_path / "build/gui.py").exists()
        finally:
            window.destroy()


def test_hidden_only_frame_does_not_replace_build(figma, tmp_path):
    output = tmp_path / "build"
    output.mkdir()
    (output / "gui.py").write_text("original")
    figma((200, document([layer("2:1", "Button", visible=False)]), {}))
    with pytest.raises(RuntimeError, match="No visible layers"):
        Designer("token", "key", output).design(clean=True)
    assert (output / "gui.py").read_text() == "original"


def test_shape_and_label_alignment(figma, tmp_path):
    data = document([
        layer("2:1", "Divider", "LINE", absoluteBoundingBox={"x": 10, "y": 20, "width": 80, "height": 0}),
        layer("2:2", "Title", "TEXT", characters="Title", style={"textAlignHorizontal": "CENTER"}),
    ])
    calls = figma((200, data, {}))
    code = Designer("token", "key", tmp_path / "build").to_code()[0]
    assert "canvas.create_line(" in code
    assert "width=1.0" in code
    assert 'anchor="n"' in code and 'justify="center"' in code
    assert len(calls) == 1


def test_invalid_dimensions_fail_before_image_download(figma, tmp_path):
    calls = figma((200, document([layer("2:1", "Image", absoluteBoundingBox={"x": 0})]), {}))
    with pytest.raises(FigmaAPIError, match="Invalid dimensions"):
        Designer("token", "key", tmp_path / "build").design()
    assert len(calls) == 1
    assert not (tmp_path / "build").exists()


def test_non_clean_generation_preserves_user_files_and_rejects_links(figma, tmp_path):
    data = document([layer("2:1", "Rectangle")])
    figma((200, data, {}))
    output = tmp_path / "build"
    output.mkdir()
    original = tmp_path / "custom.py"
    original.write_text("original")
    (output / "gui.py").symlink_to(original)
    designer = Designer("token", "key", output)
    with pytest.raises(RuntimeError, match="symbolic link"):
        designer.design()
    assert original.read_text() == "original"
    (output / "gui.py").unlink()
    (output / "notes").write_text("keep")
    designer.design()
    assert (output / "notes").read_text() == "keep"
    assert (output / "gui.py").exists()
