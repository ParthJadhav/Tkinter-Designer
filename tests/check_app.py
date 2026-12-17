"""Launch each generated app in its own process, with a single Tk interpreter."""

from pathlib import Path
import runpy
import sys
import tkinter as tk


def check_app(build, style):
    module = runpy.run_path(str(build / "gui.py"))
    app = module["GeneratedApp"]() if style != "script" else None
    root = app.window if app else module["window"]
    try:
        root.update()
        parent = app.pages[0] if style == "pages" else root
        widgets = parent.winfo_children()
        button = next(w for w in widgets if isinstance(w, module["ImageButton"]))
        assert button.bind("<Enter>") and button.bind("<Leave>")
        entry = next(w for w in widgets if isinstance(w, tk.Entry))
        entry.insert(0, "Hello")
        assert entry.get() == "Hello"
        radios = [w for w in widgets if isinstance(w, tk.Radiobutton)]
        for i, radio in enumerate(radios, 1):
            radio.invoke()
            assert parent.radio_var.get() == str(i)
        for check in (w for w in widgets if isinstance(w, tk.Checkbutton)):
            check.invoke()
            assert check.variable.get()
        if style == "pages":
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
