"""An output folder that can't be written is reported before Figma is contacted."""

import errno
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from tkdesigner import cli
from tkdesigner.utils import check_output_writable


@pytest.fixture
def locked(tmp_path, monkeypatch):
    """A folder that refuses new entries, even for root and on Windows."""
    folder = tmp_path / "locked"
    folder.mkdir()
    mkdir = Path.mkdir

    def refuse(self, *args, **kwargs):
        if self.parent == folder:
            raise PermissionError(errno.EACCES, "Permission denied", str(self))
        return mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", refuse)
    return folder


@pytest.mark.parametrize("output", ["", "new/nested"])
def test_cli_reports_unwritable_folder_without_calling_figma(figma, locked, monkeypatch, capsys, output):
    calls = figma((403, {}, {}))
    monkeypatch.setattr(sys, "argv", ["tkdesigner", "ABC", "token", "-o", str(locked / output)])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    assert calls == []
    err = capsys.readouterr().err
    assert f"Generation failed: Cannot write to `{locked}`: Permission denied" in err
    assert ".tkdesigner-" not in err


def test_desktop_reports_unwritable_folder_without_starting(locked, monkeypatch):
    pytest.importorskip("tkinter")
    from gui import gui
    errors = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *args: errors.append(args))
    # Only the entries exist, so going on to generate would raise AttributeError.
    window = SimpleNamespace(**{
        f"{name}_entry": SimpleNamespace(get=lambda value=value: value)
        for name, value in (("token", "token"), ("url", "ABC"), ("path", str(locked)))
    })
    gui.DesignerWindow.start_generation(window)
    [(title, message)] = errors
    assert title == "Invalid input"
    assert f"Cannot write to `{locked}`" in message


def test_missing_parents_pass_and_nothing_is_left_behind(tmp_path):
    check_output_writable(tmp_path / "new/nested/build")
    assert list(tmp_path.iterdir()) == []


def test_missing_root_is_an_error(monkeypatch):
    monkeypatch.setattr(Path, "exists", lambda self: False)
    monkeypatch.setattr(Path, "mkdir", lambda self: (_ for _ in ()).throw(FileNotFoundError(errno.ENOENT, "Not found")))
    with pytest.raises(RuntimeError, match="Not found"):
        check_output_writable(Path("/missing/build"))
