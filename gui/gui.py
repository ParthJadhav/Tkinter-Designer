"""Desktop entry point. All Tk calls stay on the main thread."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, messagebox
import webbrowser

from PIL import Image, ImageTk

# Allow running python gui/gui.py from a source checkout.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tkdesigner.designer import Designer
from tkdesigner.utils import build_path, check_output_writable, parse_figma_url


ASSETS_PATH = Path(__file__).resolve().parent / "assets"


def generate(token, reference, output, clean):
    designer = Designer(token, reference.file_key, output, node_id=reference.node_id)
    designer.design(clean=clean)


def know_more_clicked(event):
    webbrowser.open_new_tab(
        "https://github.com/ParthJadhav/Tkinter-Designer/blob/master/docs/instructions.md")


class DesignerWindow(tk.Tk):
    def __init__(self, executor):
        super().__init__()
        self.executor = executor
        self.image_refs = []
        logo = self.load_photo_image(ASSETS_PATH / "iconbitmap.gif")
        self.iconphoto(True, logo)
        self.title("Tkinter Designer")

        self.geometry("862x519")
        self.configure(bg="#3A7FF6")
        canvas = tk.Canvas(
            self, bg="#3A7FF6", height=519, width=862,
            bd=0, highlightthickness=0, relief="ridge")
        canvas.place(x=0, y=0)
        canvas.create_rectangle(431, 0, 431 + 431, 0 + 519, fill="#FCFCFC", outline="")

        text_box_bg = self.load_photo_image(ASSETS_PATH / "TextBox_Bg.png")
        canvas.create_image(650.5, 167.5, image=text_box_bg)
        canvas.create_image(650.5, 248.5, image=text_box_bg)
        canvas.create_image(650.5, 329.5, image=text_box_bg)

        self.token_entry = tk.Entry(
            self,
            show="*",
            bd=0, bg="#F6F7F9", fg="#000716", insertbackground="#000716",
            highlightthickness=0)
        self.token_entry.place(x=490.0, y=137+25, width=321.0, height=35)
        self.token_entry.focus()

        self.url_entry = tk.Entry(
            self,
            bd=0, bg="#F6F7F9", fg="#000716", insertbackground="#000716",
            highlightthickness=0)
        self.url_entry.place(x=490.0, y=218+25, width=321.0, height=35)

        self.path_entry = tk.Entry(
            self,
            bd=0, bg="#F6F7F9", fg="#000716", insertbackground="#000716",
            highlightthickness=0)
        self.path_entry.place(x=490.0, y=299+25, width=282.0, height=35)

        path_picker_img = self.load_photo_image(ASSETS_PATH / "path_picker.png")
        self.path_picker_button = tk.Button(
            self,
            image=path_picker_img,
            borderwidth=0,
            highlightthickness=0,
            command=self.select_path,
            relief='flat')

        self.path_picker_button.place(
            x=783, y=319,
            width=24,
            height=22)

        canvas.create_text(
            490.0, 156.0, text="Personal access token", fill="#515486",
            font=("Arial-BoldMT", int(13.0)), anchor="w")
        canvas.create_text(
            490.0, 234.5, text="File URL", fill="#515486",
            font=("Arial-BoldMT", int(13.0)), anchor="w")
        canvas.create_text(
            490.0, 315.5, text="Output Path",
            fill="#515486", font=("Arial-BoldMT", int(13.0)), anchor="w")

        canvas.create_text(
            573.5, 88.0, text="Enter the details.",
            fill="#515486", font=("Arial-BoldMT", int(22.0)))

        title = tk.Label(
            self,
            text="Welcome to Tkinter Designer", bg="#3A7FF6",
            fg="white", justify="left", font=("Arial-BoldMT", int(20.0)))
        title.place(x=20.0, y=120.0)
        canvas.create_rectangle(25, 160, 33 + 60, 160 + 5, fill="#FCFCFC", outline="")

        info_text = tk.Label(
            self,
            text="Tkinter Designer uses the Figma API\n"
            "to analyse a design file, then creates\n"
            "the respective code and files needed\n"
            "for your GUI.\n\n"

            "Even this GUI was created\n"
            "using Tkinter Designer.",
            bg="#3A7FF6", fg="white", justify="left",
            font=("Georgia", int(16.0)))

        info_text.place(x=20.0, y=200.0)

        know_more = tk.Label(
            self,
            text="Click here for instructions",
            bg="#3A7FF6", fg="white", justify="left", cursor="hand2")
        know_more.place(x=20, y=400)
        know_more.bind('<Button-1>', know_more_clicked)

        generate_btn_img = self.load_photo_image(ASSETS_PATH / "generate.png")
        self.generate_btn = tk.Button(
            self,
            image=generate_btn_img, borderwidth=0, highlightthickness=0,
            command=self.start_generation, relief="flat")
        self.generate_btn.place(x=557, y=401, width=180, height=55)

        self.resizable(False, False)
        self.status = tk.Label(self, bg="#FCFCFC", fg="#515486")
        self.status.place(x=647, y=475, anchor="center")

    def load_photo_image(self, path):
        try:
            image = tk.PhotoImage(master=self, file=path)
        except tk.TclError:
            with Image.open(path) as source:
                image = ImageTk.PhotoImage(source, master=self)
        self.image_refs.append(image)
        return image

    def select_path(self):
        directory = filedialog.askdirectory(parent=self)
        if directory:
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, directory)

    def set_busy(self, busy):
        for widget in (self.generate_btn, self.path_picker_button, self.path_entry, self.url_entry, self.token_entry):
            widget.configure(state=tk.DISABLED if busy else tk.NORMAL)
        self.status.configure(text="Generating…" if busy else "")

    def show_result(self, future, output):
        if not future.done():
            self.after(100, self.show_result, future, output)
            return
        self.set_busy(False)
        try:
            future.result()
        except Exception as exc:
            messagebox.showerror("Generation failed", str(exc))
            return
        messagebox.showinfo("Success", f"Project successfully generated at {output}.")

    def start_generation(self):
        token = self.token_entry.get().strip()
        if not token:
            messagebox.showerror("Missing token", "Enter your Figma personal access token.")
            return
        try:
            reference = parse_figma_url(self.url_entry.get())
            output = build_path(self.path_entry.get())
            clean = output.exists() and any(output.iterdir())
            check_output_writable(output)
        except (ValueError, OSError, RuntimeError) as exc:
            messagebox.showerror("Invalid input", str(exc))
            return
        if clean and not messagebox.askyesno("Replace build?", f"Replace all contents of {output}?"):
            return
        self.set_busy(True)
        future = self.executor.submit(generate, token, reference, output, clean)
        self.after(100, self.show_result, future, output)


def main():
    with ThreadPoolExecutor(max_workers=1) as executor:
        DesignerWindow(executor).mainloop()


if __name__ == "__main__":
    main()
