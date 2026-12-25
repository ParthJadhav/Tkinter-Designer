"""Keep a finished build when the previous one cannot be moved."""

from pathlib import Path
import sys

import pytest

from tkdesigner import cli


def test_new_build_is_kept_when_old_build_is_locked(figma, tmp_path, monkeypatch, capsys):
    output = tmp_path / "build"
    output.mkdir()
    (output / "gui.py").write_text("original")
    box = {"x": 0, "y": 0, "width": 80, "height": 20}
    button = {"id": "2:1", "name": "Button", "type": "RECTANGLE", "absoluteBoundingBox": box}
    frame = {"id": "1:1", "type": "FRAME", "absoluteBoundingBox": box, "children": [button]}
    figma((200, {"document": {"children": [frame]}}, {}),
          (200, {"images": {"2:1": "https://cdn.example/1"}}, {}), (200, figma.png, {}))
    rename = Path.rename

    def locked(path, target):
        if path == output:
            raise PermissionError(13, "The folder is in use")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", locked)
    monkeypatch.setattr(sys, "argv", ["tkdesigner", "ABC", "token", "-o", str(tmp_path), "--force"])
    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 1
    assert [path.name for path in output.iterdir()] == ["gui.py"]
    assert (output / "gui.py").read_text() == "original"
    saved, = set(tmp_path.iterdir()) - {output}
    assert saved.name.startswith("build-")
    assert "button_1" in (saved / "gui.py").read_text()
    assert (saved / "assets/frame0/button_1.png").exists()
    assert capsys.readouterr().err == (
        f"Generation failed: Could not replace `{output}`: The folder is in use. "
        f"The new build was saved to `{saved}`.\n")
