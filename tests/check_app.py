"""Launch each generated app in its own process, with a single Tk interpreter."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import runpy
import sys
import tkinter as tk
from tkinter import ttk


def check_app(build, style):
    module = runpy.run_path(str(build / "gui.py"))
    app = module["GeneratedApp"]() if style != "script" else None
    root = app.window if app else module["window"]
    try:
        root.update()
        parent = app.pages[0] if style == "pages" else root
        widgets = parent.winfo_children()
        button = next(w for w in widgets if isinstance(w, module["ImageButton"]))
        assert isinstance(button, tk.Label)
        with redirect_stdout(StringIO()) as output:
            button.event_generate("<Button-1>")
        assert output.getvalue().strip() == "button_1 clicked"
        assert button.bind("<Enter>") and button.bind("<Leave>")
        for kind in (tk.Entry, ttk.Treeview, ttk.Notebook):
            assert any(isinstance(w, kind) for w in widgets), kind
        radios = [w for w in widgets if isinstance(w, tk.Radiobutton)]
        assert len(radios) == 2
        for i, radio in enumerate(radios, 1):
            radio.invoke()
            assert parent.radio_var.get() == str(i)
        checks = [w for w in widgets if isinstance(w, tk.Checkbutton)]
        assert len(checks) == 2
        for check in checks:
            check.invoke()
            assert check.variable.get()
        if style == "pages":
            assert ttk.Style(root).theme_use() == "clam"
            assert module["relative_to_assets"]("icon.png") == build / "assets/frame1/icon.png"
            app.next_button.invoke()
            root.update()
            assert app.current_page == 1
            assert app.pages[1].winfo_width() == 380
            assert app.next_button.winfo_y() >= 260
            assert app.next_button["state"] == "disabled"
            app.previous_button.invoke()
            assert app.current_page == 0
    finally:
        root.destroy()


if __name__ == "__main__":
    check_app(Path(sys.argv[1]), sys.argv[2])
