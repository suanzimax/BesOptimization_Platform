from __future__ import annotations

import argparse
import platform
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np

from tiff_charge_analyzer import (
    UserCancelledError,
    load_signal_stack,
    make_reference_image,
    normalize_for_display,
    write_grayscale_png,
)


TIFF_SUFFIXES = {".tif", ".tiff"}


def list_tiff_files(folder: Path) -> list[Path]:
    return sorted(
        [path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in TIFF_SUFFIXES],
        key=lambda item: item.name.lower(),
    )


def resolve_initial_path(input_arg: Optional[str]) -> Path:
    if input_arg:
        path = Path(input_arg).expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"Path does not exist: {path}")
        return path

    if platform.system() == "Darwin":
        script = (
            'POSIX path of (choose file with prompt "Select TIFF File or a file inside the target folder" '
            'of type {"tif", "tiff"})'
        )
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if result.returncode == 0:
            selected = result.stdout.strip()
            if selected:
                return Path(selected).expanduser().resolve()
        if "User canceled" in result.stderr:
            raise UserCancelledError("TIFF selection was cancelled.")

    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:
        raise RuntimeError(
            "No path was provided, and the file picker is unavailable. Pass a TIFF file or folder explicitly. "
            f"Picker import failed: {exc}"
        ) from exc

    root = tk.Tk()
    root.withdraw()
    root.update()
    selected = filedialog.askopenfilename(
        title="Select a TIFF file in the folder you want to browse",
        filetypes=[("TIFF files", "*.tif *.tiff"), ("All files", "*.*")],
    )
    root.destroy()
    if not selected:
        raise UserCancelledError("TIFF selection was cancelled.")
    return Path(selected).expanduser().resolve()


class TiffFolderViewer:
    def __init__(self, initial_path: Path) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.tk = tk
        self.ttk = ttk
        self.root = tk.Tk()
        self.root.title("TIFF Folder Viewer")
        self.root.geometry("1500x950")

        self.photo: tk.PhotoImage | None = None
        self.current_index = 0
        self.files: list[Path] = []
        self.current_folder: Path | None = None

        self.path_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Ready")
        self.info_var = tk.StringVar(value="")
        self.goto_var = tk.StringVar()

        self._build_layout()
        self._load_from_path(initial_path)
        self.root.bind("<Left>", lambda _: self.show_previous())
        self.root.bind("<Right>", lambda _: self.show_next())
        self.root.bind("<Control-o>", lambda _: self.open_file())
        self.root.bind("<Control-d>", lambda _: self.open_folder())
        self.root.bind("<Escape>", lambda _: self.clear_image())

    def _build_layout(self) -> None:
        tk = self.tk
        ttk = self.ttk

        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(1, weight=1)

        top = ttk.Frame(self.root, padding=8)
        top.grid(row=0, column=0, columnspan=2, sticky="ew")
        top.columnconfigure(7, weight=1)

        ttk.Button(top, text="Open File", command=self.open_file).grid(row=0, column=0, padx=4)
        ttk.Button(top, text="Open Folder", command=self.open_folder).grid(row=0, column=1, padx=4)
        ttk.Button(top, text="Prev", command=self.show_previous).grid(row=0, column=2, padx=4)
        ttk.Button(top, text="Next", command=self.show_next).grid(row=0, column=3, padx=4)
        ttk.Button(top, text="Clear Current", command=self.clear_image).grid(row=0, column=4, padx=4)
        ttk.Label(top, text="Jump:").grid(row=0, column=5, padx=(12, 4))
        entry = ttk.Entry(top, textvariable=self.goto_var, width=8)
        entry.grid(row=0, column=6, padx=4)
        entry.bind("<Return>", lambda _: self.jump_to_name())
        ttk.Button(top, text="Go", command=self.jump_to_name).grid(row=0, column=7, padx=4, sticky="w")

        left = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        left.grid(row=1, column=0, sticky="ns")
        left.rowconfigure(1, weight=1)
        ttk.Label(left, text="TIFF files").grid(row=0, column=0, sticky="w", pady=(0, 4))

        self.file_list = tk.Listbox(left, width=42, exportselection=False)
        self.file_list.grid(row=1, column=0, sticky="ns")
        self.file_list.bind("<<ListboxSelect>>", self._on_select)

        right = ttk.Frame(self.root, padding=(0, 0, 8, 8))
        right.grid(row=1, column=1, sticky="nsew")
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(right, bg="black", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")

        bottom = ttk.Frame(self.root, padding=8)
        bottom.grid(row=2, column=0, columnspan=2, sticky="ew")
        bottom.columnconfigure(1, weight=1)
        ttk.Label(bottom, text="Current:").grid(row=0, column=0, sticky="w")
        ttk.Label(bottom, textvariable=self.path_var).grid(row=0, column=1, sticky="w")
        ttk.Label(bottom, textvariable=self.info_var).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(bottom, textvariable=self.status_var).grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

    def _load_from_path(self, input_path: Path) -> None:
        folder = input_path if input_path.is_dir() else input_path.parent
        self.current_folder = folder
        self.files = list_tiff_files(folder)
        if not self.files:
            raise FileNotFoundError(f"No TIFF files found in folder: {folder}")

        self.file_list.delete(0, self.tk.END)
        for path in self.files:
            self.file_list.insert(self.tk.END, path.name)

        if input_path.is_file() and input_path in self.files:
            self.current_index = self.files.index(input_path)
        else:
            self.current_index = 0
        self._show_current_file()

    def _fit_image(self, image: np.ndarray, max_w: int, max_h: int) -> np.ndarray:
        height, width = image.shape
        if max_w <= 1 or max_h <= 1:
            return image
        scale = min(max_w / width, max_h / height, 1.0)
        target_w = max(1, int(round(width * scale)))
        target_h = max(1, int(round(height * scale)))
        if target_w == width and target_h == height:
            return image
        y_idx = np.linspace(0, height - 1, target_h).astype(np.int32)
        x_idx = np.linspace(0, width - 1, target_w).astype(np.int32)
        return image[np.ix_(y_idx, x_idx)]

    def _array_to_photo(self, image: np.ndarray):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            temp_path = Path(tmp.name)
        try:
            write_grayscale_png(temp_path, image)
            photo = self.tk.PhotoImage(file=str(temp_path))
        finally:
            temp_path.unlink(missing_ok=True)
        return photo

    def _show_current_file(self) -> None:
        path = self.files[self.current_index]
        signal, original_shape = load_signal_stack(path)
        reference = make_reference_image(signal)
        display = normalize_for_display(reference)

        self.root.update_idletasks()
        canvas_w = max(100, self.canvas.winfo_width())
        canvas_h = max(100, self.canvas.winfo_height())
        display = self._fit_image(display, canvas_w, canvas_h)

        self.photo = self._array_to_photo(display)
        self.canvas.delete("all")
        self.canvas.create_image(canvas_w // 2, canvas_h // 2, image=self.photo, anchor="center")

        self.file_list.selection_clear(0, self.tk.END)
        self.file_list.selection_set(self.current_index)
        self.file_list.see(self.current_index)

        self.path_var.set(str(path))
        self.info_var.set(
            f"Folder: {self.current_folder} | File {self.current_index + 1}/{len(self.files)} | "
            f"Original shape: {original_shape} | Display shape: {reference.shape}"
        )
        self.status_var.set("Keys: Left/Right switch files, Esc clears current display, Ctrl+O open file, Ctrl+D open folder")
        self.root.title(f"TIFF Folder Viewer - {path.name}")

    def _on_select(self, _event) -> None:
        selection = self.file_list.curselection()
        if not selection:
            return
        self.current_index = int(selection[0])
        self._show_current_file()

    def show_previous(self) -> None:
        if not self.files:
            return
        self.current_index = (self.current_index - 1) % len(self.files)
        self._show_current_file()

    def show_next(self) -> None:
        if not self.files:
            return
        self.current_index = (self.current_index + 1) % len(self.files)
        self._show_current_file()

    def clear_image(self) -> None:
        self.canvas.delete("all")
        self.status_var.set("Current image cleared. Choose another TIFF from the list or use Prev/Next/Open.")

    def jump_to_name(self) -> None:
        keyword = self.goto_var.get().strip().lower()
        if not keyword:
            self.status_var.set("Enter a file name fragment in Jump.")
            return
        for idx, path in enumerate(self.files):
            if keyword in path.name.lower():
                self.current_index = idx
                self._show_current_file()
                return
        self.status_var.set(f"No TIFF matched: {keyword}")

    def open_file(self) -> None:
        from tkinter import filedialog

        selected = filedialog.askopenfilename(
            title="Open TIFF file",
            filetypes=[("TIFF files", "*.tif *.tiff"), ("All files", "*.*")],
            initialdir=str(self.current_folder) if self.current_folder else None,
        )
        if not selected:
            return
        self._load_from_path(Path(selected).expanduser().resolve())

    def open_folder(self) -> None:
        from tkinter import filedialog

        selected = filedialog.askdirectory(
            title="Open folder containing TIFF files",
            initialdir=str(self.current_folder) if self.current_folder else None,
        )
        if not selected:
            return
        self._load_from_path(Path(selected).expanduser().resolve())

    def run(self) -> None:
        self.root.mainloop()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Browse TIFF files inside a folder without restarting the viewer.")
    parser.add_argument("path", nargs="?", help="A TIFF file or a folder containing TIFF files.")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        initial_path = resolve_initial_path(args.path)
        viewer = TiffFolderViewer(initial_path)
        viewer.run()
    except UserCancelledError as exc:
        print(str(exc))
    except Exception as exc:
        parser.exit(status=1, message=f"Error: {exc}\n")


if __name__ == "__main__":
    main()
