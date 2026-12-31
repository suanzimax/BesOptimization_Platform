from __future__ import annotations

import argparse
from pathlib import Path

import tkinter as tk

from tiff_tools_common import (
    DEFAULT_CENTER_CONFIG_PATH,
    UserCancelledError,
    choose_directory,
    create_temp_preview_file,
    draw_horizontal_line,
    draw_vertical_line,
    load_saved_center,
    load_signal_stack,
    make_reference_image,
    make_rgb_overlay,
    resize_nearest,
    save_center,
    select_point_interactively,
    validate_center,
    write_ppm,
)


class TiffViewerApp:
    def __init__(self, initial_path: Path | None = None) -> None:
        self.root = tk.Tk()
        self.root.title("TIFF Viewer")
        self.root.geometry("1400x900")

        self.current_dir: Path | None = None
        self.files: list[Path] = []
        self.current_index = -1
        self.preview_path = create_temp_preview_file(".ppm")
        self.photo: tk.PhotoImage | None = None
        self.saved_center: tuple[int, int] | None = load_saved_center()

        self._build_ui()
        self._bind_events()

        if initial_path is not None:
            if initial_path.is_file():
                self.load_directory(initial_path.parent, initial_file=initial_path)
            else:
                self.load_directory(initial_path)
        else:
            selected_dir = choose_directory()
            if selected_dir is not None:
                self.load_directory(selected_dir)

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self) -> None:
        main = tk.Frame(self.root)
        main.pack(fill=tk.BOTH, expand=True)

        sidebar = tk.Frame(main, width=320)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)

        controls = tk.Frame(sidebar)
        controls.pack(fill=tk.X, padx=8, pady=8)

        tk.Button(controls, text="Open Folder", command=self.select_directory).pack(fill=tk.X)
        tk.Button(controls, text="Previous", command=self.show_previous).pack(fill=tk.X, pady=(6, 0))
        tk.Button(controls, text="Next", command=self.show_next).pack(fill=tk.X, pady=(6, 0))
        tk.Button(controls, text="Set Saved Center", command=self.set_saved_center_for_current).pack(fill=tk.X, pady=(6, 0))

        self.dir_label = tk.Label(sidebar, text="No folder selected", anchor="w", justify=tk.LEFT, wraplength=300)
        self.dir_label.pack(fill=tk.X, padx=8, pady=(4, 6))

        self.file_list = tk.Listbox(sidebar, exportselection=False)
        self.file_list.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        viewer = tk.Frame(main)
        viewer.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.image_label = tk.Label(viewer, bg="black")
        self.image_label.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        self.info_label = tk.Label(viewer, anchor="w", justify=tk.LEFT)
        self.info_label.pack(fill=tk.X, padx=8, pady=(0, 8))

    def _bind_events(self) -> None:
        self.file_list.bind("<<ListboxSelect>>", self.on_select)
        self.root.bind("<Left>", lambda _: self.show_previous())
        self.root.bind("<Right>", lambda _: self.show_next())
        self.root.bind("<Up>", lambda _: self.show_previous())
        self.root.bind("<Down>", lambda _: self.show_next())

    def select_directory(self) -> None:
        selected = choose_directory(self.current_dir)
        if selected is not None:
            self.load_directory(selected)

    def load_directory(self, directory: Path, initial_file: Path | None = None) -> None:
        files = sorted(
            [*directory.glob("*.tif"), *directory.glob("*.tiff")],
            key=lambda path: path.name.lower(),
        )
        self.current_dir = directory
        self.files = files
        self.current_index = -1
        self.dir_label.config(text=str(directory))
        self.file_list.delete(0, tk.END)

        for file_path in self.files:
            self.file_list.insert(tk.END, file_path.name)

        if not self.files:
            self.image_label.config(image="", text="This folder has no .tif/.tiff files.", fg="white")
            self.info_label.config(text="")
            return

        if initial_file is not None and initial_file in self.files:
            index = self.files.index(initial_file)
        else:
            index = 0
        self.show_index(index)

    def on_select(self, _: object) -> None:
        selection = self.file_list.curselection()
        if not selection:
            return
        self.show_index(int(selection[0]))

    def show_previous(self) -> None:
        if not self.files:
            return
        self.show_index((self.current_index - 1) % len(self.files))

    def show_next(self) -> None:
        if not self.files:
            return
        self.show_index((self.current_index + 1) % len(self.files))

    def show_index(self, index: int) -> None:
        if index < 0 or index >= len(self.files):
            return
        self.current_index = index
        self.file_list.selection_clear(0, tk.END)
        self.file_list.selection_set(index)
        self.file_list.activate(index)
        self.file_list.see(index)

        file_path = self.files[index]
        signal, original_shape = load_signal_stack(file_path)
        reference = make_reference_image(signal)
        overlay = make_rgb_overlay(reference)

        center_text = "Saved center: none"
        if self.saved_center is not None:
            try:
                center_x, center_y = validate_center(self.saved_center, reference.shape)
                draw_horizontal_line(overlay, center_y, (255, 255, 0), thickness=1)
                draw_vertical_line(overlay, center_x, (255, 255, 0), thickness=1)
                center_text = f"Saved center: x={center_x}, y={center_y}"
            except ValueError:
                center_text = f"Saved center invalid for this image: {self.saved_center}"

        self.root.update_idletasks()
        available_w = max(self.image_label.winfo_width(), 400)
        available_h = max(self.image_label.winfo_height(), 400)
        scale = min(available_w / overlay.shape[1], available_h / overlay.shape[0], 1.0)
        canvas_w = max(1, int(round(overlay.shape[1] * scale)))
        canvas_h = max(1, int(round(overlay.shape[0] * scale)))
        resized = resize_nearest(overlay, canvas_h, canvas_w)
        write_ppm(self.preview_path, resized)

        self.photo = tk.PhotoImage(file=str(self.preview_path))
        self.image_label.config(image=self.photo, text="")
        self.info_label.config(
            text=(
                f"File: {file_path.name}\n"
                f"Original shape: {original_shape}\n"
                f"Analysis shape: {tuple(int(v) for v in reference.shape)}\n"
                f"Min/Max: {float(reference.min()):.3f} / {float(reference.max()):.3f}\n"
                f"{center_text}\n"
                f"Center config: {DEFAULT_CENTER_CONFIG_PATH}"
            )
        )

    def set_saved_center_for_current(self) -> None:
        if self.current_index < 0 or self.current_index >= len(self.files):
            return
        file_path = self.files[self.current_index]
        signal, _ = load_signal_stack(file_path)
        reference = make_reference_image(signal)
        center_x, center_y = select_point_interactively(reference, title=f"Select Center: {file_path.name}")
        save_center(center_x, center_y)
        self.saved_center = (center_x, center_y)
        self.show_index(self.current_index)

    def on_close(self) -> None:
        self.preview_path.unlink(missing_ok=True)
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Browse TIFF files inside a folder.")
    parser.add_argument(
        "path",
        nargs="?",
        help="Optional TIFF file or folder path. If omitted, a folder picker opens.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    initial_path: Path | None = None
    if args.path:
        initial_path = Path(args.path).expanduser().resolve()
        if not initial_path.exists():
            parser.error(f"Path does not exist: {initial_path}")
        if not (initial_path.is_file() or initial_path.is_dir()):
            parser.error(f"Path is neither a file nor a directory: {initial_path}")

    try:
        app = TiffViewerApp(initial_path)
        app.run()
    except UserCancelledError as exc:
        print(str(exc))


if __name__ == "__main__":
    main()
