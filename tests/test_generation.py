from tkdesigner.designer import Designer
from tkdesigner.figma.custom_elements import TextEntry
from tkdesigner.figma.frame import Frame
from tkdesigner.template import CLASS_TEMPLATE, TEMPLATE


def solid_fill(r, g, b):
    return [{"type": "SOLID", "color": {"r": r, "g": g, "b": b, "a": 1}}]


def frame_node(children=None):
    return {
        "id": "1:1",
        "name": "Window",
        "type": "FRAME",
        "absoluteBoundingBox": {"x": 100, "y": 50, "width": 320, "height": 240},
        "fills": solid_fill(1, 1, 1),
        "children": children or [],
    }


def test_generated_code_preserves_negative_coordinates_and_escapes_text(tmp_path):
    child = {
        "id": "2:1",
        "name": "Title",
        "type": "TEXT",
        "absoluteBoundingBox": {"x": 75, "y": 60, "width": 100, "height": 20},
        "fills": solid_fill(0, 0.5, 0),
        "characters": 'Hello "Tk"\nDesigner',
        "style": {
            "fontFamily": "Fira Code",
            "fontSize": 14,
            "fontWeight": 700,
            "italic": True,
        },
    }

    frame = Frame(frame_node([child]), object(), tmp_path, 0)
    code = frame.to_code(TEMPLATE)

    assert "canvas.create_text( -25, 10," in " ".join(code.split())
    assert 'text="Hello \\"Tk\\"\\nDesigner"' in code
    assert 'font=("Fira Code", 14 * -1, "bold", "italic")' in code
    assert 'if __name__ == "__main__":' in code
    compile(code, "gui.py", "exec")


def test_textbox_names_generate_entry_widgets(tmp_path):
    element = {
        "id": "2:2",
        "name": "textbox",
        "type": "RECTANGLE",
        "absoluteBoundingBox": {"x": 110, "y": 75, "width": 160, "height": 40},
        "fills": solid_fill(0, 0, 0),
    }

    entry = TextEntry(element, Frame(frame_node([]), object(), tmp_path, 0), "entry.png", id_="1")
    code = entry.to_code()

    assert "entry_1 = Entry(" in code
    assert "load_photo_image(\n    relative_to_assets" in code
    assert 'fg="#FFFFFF"' in code
    assert 'insertbackground="#FFFFFF"' in code


def test_class_template_compiles_for_simple_frame(tmp_path):
    child = {
        "id": "2:3",
        "name": "Rectangle",
        "type": "RECTANGLE",
        "absoluteBoundingBox": {"x": 120, "y": 80, "width": 80, "height": 32},
        "fills": solid_fill(0.9, 0.2, 0.2),
        "cornerRadius": 8,
    }

    frame = Frame(frame_node([child]), object(), tmp_path, 0)
    code = frame.to_code(CLASS_TEMPLATE)

    assert "create_rounded_rectangle( canvas, 20, 30, 100, 62, 8.0," in " ".join(code.split())
    assert "ASSETS_PATH = OUTPUT_PATH / Path(r\"assets/frame0\")" in code
    assert 'if __name__ == "__main__":' in code
    compile(code, "gui.py", "exec")


def test_design_clean_removes_stale_build_files(tmp_path):
    output_path = tmp_path / "build"
    output_path.mkdir()
    stale_file = output_path / "stale.txt"
    stale_file.write_text("old", encoding="UTF-8")

    designer = Designer.__new__(Designer)
    designer.output_path = output_path
    designer.to_code = lambda: ["print('new')"]

    designer.design(clean=True)

    assert not stale_file.exists()
    assert output_path.joinpath("gui.py").read_text(encoding="UTF-8") == "print('new')"


def test_designer_uses_selected_node_when_url_has_node_id():
    designer = Designer.__new__(Designer)
    designer.node_id = "2:4"
    designer.file_data = {
        "document": {
            "children": [
                {
                    "id": "0:1",
                    "type": "CANVAS",
                    "children": [
                        frame_node([
                            {
                                "id": "2:4",
                                "name": "Nested",
                                "type": "FRAME",
                                "absoluteBoundingBox": {
                                    "x": 0,
                                    "y": 0,
                                    "width": 100,
                                    "height": 100,
                                },
                                "fills": solid_fill(1, 1, 1),
                                "children": [{"id": "leaf", "type": "TEXT"}],
                            }
                        ])
                    ],
                }
            ]
        }
    }

    frames = designer._target_frame_nodes()

    assert [frame["id"] for frame in frames] == ["2:4"]
