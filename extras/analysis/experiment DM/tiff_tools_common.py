from __future__ import annotations

import argparse
import json
import platform
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Sequence

import numpy as np


DEFAULT_BACKGROUND_ROI = (0, 4, 50, 50)
DEFAULT_CENTER_CONFIG_PATH = Path(__file__).with_name(".tiff_center_config.json")


class UserCancelledError(Exception):
    pass


def load_signal_stack(path: Path) -> tuple[np.ndarray, tuple[int, ...]]:
    import tifffile

    raw = tifffile.imread(path)
    original_shape = tuple(int(v) for v in raw.shape)
    signal = to_signal_stack(np.asarray(raw, dtype=np.float64))
    return signal, original_shape


def to_signal_stack(data: np.ndarray) -> np.ndarray:
    if data.ndim < 2:
        raise ValueError("TIFF data must be at least 2D.")

    if data.shape[-1] in (3, 4):
        rgb = data[..., :3]
        gray = 0.2989 * rgb[..., 0] + 0.5870 * rgb[..., 1] + 0.1140 * rgb[..., 2]
        if gray.ndim == 2:
            return gray[np.newaxis, ...]
        return gray.reshape(-1, gray.shape[-2], gray.shape[-1])

    if data.ndim == 2:
        return data[np.newaxis, ...]

    return data.reshape(-1, data.shape[-2], data.shape[-1])


def make_reference_image(signal: np.ndarray) -> np.ndarray:
    return signal.mean(axis=0)


def parse_roi(values: Optional[Sequence[int]], image_shape: tuple[int, int]) -> tuple[int, int, int, int]:
    if values is None:
        raise ValueError("ROI is not provided.")
    if len(values) != 4:
        raise ValueError("ROI must be four integers: x y w h.")

    x, y, w, h = (int(v) for v in values)
    height, width = image_shape
    if w <= 0 or h <= 0:
        raise ValueError("ROI width and height must be positive.")
    if x < 0 or y < 0 or x + w > width or y + h > height:
        raise ValueError("ROI exceeds image bounds.")
    return x, y, w, h


def normalize_for_display(image: np.ndarray) -> np.ndarray:
    finite = np.isfinite(image)
    if not finite.any():
        raise ValueError("Image contains no finite values.")

    valid = image[finite]
    min_v = float(valid.min())
    max_v = float(valid.max())
    if max_v <= min_v:
        return np.zeros(image.shape, dtype=np.uint8)

    scaled = (image - min_v) / (max_v - min_v)
    return np.clip(scaled * 255.0, 0, 255).astype(np.uint8)


def resize_nearest(image: np.ndarray, target_h: int, target_w: int) -> np.ndarray:
    source_h, source_w = image.shape[:2]
    if source_h == target_h and source_w == target_w:
        return image
    y_idx = np.linspace(0, source_h - 1, target_h).astype(np.int32)
    x_idx = np.linspace(0, source_w - 1, target_w).astype(np.int32)
    if image.ndim == 2:
        return image[np.ix_(y_idx, x_idx)]
    return image[np.ix_(y_idx, x_idx, np.arange(image.shape[2]))]


def write_grayscale_png(path: Path, image: np.ndarray) -> None:
    import zlib

    image_uint8 = np.asarray(image, dtype=np.uint8)
    height, width = image_uint8.shape
    raw = b"".join(b"\x00" + image_uint8[row].tobytes() for row in range(height))
    compressed = zlib.compress(raw)

    def chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return len(data).to_bytes(4, "big") + chunk_type + data + crc.to_bytes(4, "big")

    ihdr = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 0, 0, 0, 0])
    png_bytes = b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            chunk(b"IHDR", ihdr),
            chunk(b"IDAT", compressed),
            chunk(b"IEND", b""),
        ]
    )
    path.write_bytes(png_bytes)


def write_ppm(path: Path, image: np.ndarray) -> None:
    rgb = np.asarray(image, dtype=np.uint8)
    height, width, channels = rgb.shape
    if channels != 3:
        raise ValueError("PPM writer expects an RGB image.")
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    path.write_bytes(header + rgb.tobytes())


def choose_tiff_file_via_dialog(parser: argparse.ArgumentParser) -> Path:
    if platform.system() == "Darwin":
        script = 'POSIX path of (choose file with prompt "Select TIFF File" of type {"tif", "tiff"})'
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if result.returncode == 0:
            selected = result.stdout.strip()
            if selected:
                return Path(selected).expanduser().resolve()
            parser.error("No input TIFF was selected.")
        if "User canceled" in result.stderr:
            raise UserCancelledError("TIFF file selection was cancelled.")

    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:
        parser.error(
            "No input TIFF was provided, and the file picker is unavailable. "
            f"Pass a TIFF path explicitly. Picker import failed: {exc}"
        )

    root = tk.Tk()
    root.withdraw()
    root.update()
    selected = filedialog.askopenfilename(
        title="Select TIFF File",
        filetypes=[("TIFF files", "*.tif *.tiff"), ("All files", "*.*")],
    )
    root.destroy()
    if not selected:
        raise UserCancelledError("TIFF file selection was cancelled.")
    return Path(selected).expanduser().resolve()


def resolve_input_path(input_arg: Optional[str], parser: argparse.ArgumentParser) -> Path:
    if input_arg:
        input_path = Path(input_arg).expanduser().resolve()
        if not input_path.exists():
            parser.error(f"Input TIFF does not exist: {input_path}")
        if not input_path.is_file():
            parser.error(f"Input path is not a file: {input_path}")
        return input_path
    return choose_tiff_file_via_dialog(parser)


def choose_directory(initial_dir: Optional[Path] = None) -> Optional[Path]:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception:
        return None

    root = tk.Tk()
    root.withdraw()
    root.update()
    selected = filedialog.askdirectory(
        title="Select TIFF Folder",
        initialdir=str(initial_dir) if initial_dir is not None else None,
    )
    root.destroy()
    if not selected:
        return None
    return Path(selected).expanduser().resolve()


def make_rgb_overlay(base_image: np.ndarray) -> np.ndarray:
    display = normalize_for_display(base_image)
    return np.repeat(display[..., np.newaxis], 3, axis=2)


def draw_rectangle(image: np.ndarray, roi: tuple[int, int, int, int], color: tuple[int, int, int], thickness: int = 2) -> None:
    x, y, w, h = roi
    x0 = max(0, x)
    y0 = max(0, y)
    x1 = min(image.shape[1], x + w)
    y1 = min(image.shape[0], y + h)
    if x0 >= x1 or y0 >= y1:
        return
    t = max(1, thickness)
    image[y0:min(y0 + t, y1), x0:x1] = color
    image[max(y1 - t, y0):y1, x0:x1] = color
    image[y0:y1, x0:min(x0 + t, x1)] = color
    image[y0:y1, max(x1 - t, x0):x1] = color


def draw_horizontal_line(image: np.ndarray, y: int, color: tuple[int, int, int], thickness: int = 1) -> None:
    y0 = max(0, y - thickness)
    y1 = min(image.shape[0], y + thickness + 1)
    image[y0:y1, :] = color


def draw_vertical_line(image: np.ndarray, x: int, color: tuple[int, int, int], thickness: int = 1) -> None:
    x0 = max(0, x - thickness)
    x1 = min(image.shape[1], x + thickness + 1)
    image[:, x0:x1] = color


def draw_circle(image: np.ndarray, center_x: int, center_y: int, radius: int, color: tuple[int, int, int], thickness: int = 2) -> None:
    yy, xx = np.ogrid[: image.shape[0], : image.shape[1]]
    dist_sq = (xx - center_x) ** 2 + (yy - center_y) ** 2
    outer = radius ** 2
    inner = max(radius - thickness, 0) ** 2
    ring = (dist_sq <= outer) & (dist_sq >= inner)
    image[ring] = color


def draw_text_block(
    image: np.ndarray,
    x: int,
    y: int,
    text: str,
    color: tuple[int, int, int],
    scale: int = 2,
) -> None:
    glyphs: dict[str, list[str]] = {
        "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
        "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
        "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
        "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
        "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
        "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
        "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
        "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
        "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
        "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
        "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
        "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
        "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
        "_": ["00000", "00000", "00000", "00000", "00000", "00000", "11111"],
    }

    cursor_x = x
    cursor_y = y
    block_w = 5 * scale
    block_h = 7 * scale
    spacing = scale
    for char in text.upper():
        if char == "\n":
            cursor_x = x
            cursor_y += block_h + 2 * scale
            continue
        glyph = glyphs.get(char)
        if glyph is None:
            cursor_x += block_w + spacing
            continue
        for row_index, row in enumerate(glyph):
            for col_index, value in enumerate(row):
                if value != "1":
                    continue
                y0 = cursor_y + row_index * scale
                x0 = cursor_x + col_index * scale
                y1 = min(image.shape[0], y0 + scale)
                x1 = min(image.shape[1], x0 + scale)
                if y0 < 0 or x0 < 0:
                    continue
                image[y0:y1, x0:x1] = color
        cursor_x += block_w + spacing


def create_temp_preview_file(suffix: str) -> Path:
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        return Path(tmp.name)


def load_saved_center(config_path: Path = DEFAULT_CENTER_CONFIG_PATH) -> Optional[tuple[int, int]]:
    if not config_path.exists():
        return None
    data = json.loads(config_path.read_text(encoding="utf-8"))
    if "center_x" not in data or "center_y" not in data:
        return None
    return int(data["center_x"]), int(data["center_y"])


def save_center(center_x: int, center_y: int, config_path: Path = DEFAULT_CENTER_CONFIG_PATH) -> Path:
    config_path.write_text(
        json.dumps({"center_x": int(center_x), "center_y": int(center_y)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return config_path


def validate_center(center: tuple[int, int], image_shape: tuple[int, int]) -> tuple[int, int]:
    center_x, center_y = (int(center[0]), int(center[1]))
    height, width = image_shape
    if center_x < 0 or center_y < 0 or center_x >= width or center_y >= height:
        raise ValueError(f"Center ({center_x}, {center_y}) exceeds image bounds {image_shape}.")
    return center_x, center_y


def select_point_interactively(reference_image: np.ndarray, title: str = "Select Center") -> tuple[int, int]:
    import tkinter as tk

    display = normalize_for_display(reference_image)
    image_h, image_w = display.shape
    max_display_width = 1200
    max_display_height = 800
    scale = min(max_display_width / image_w, max_display_height / image_h, 1.0)
    canvas_w = max(1, int(round(image_w * scale)))
    canvas_h = max(1, int(round(image_h * scale)))
    display_for_canvas = resize_nearest(display, canvas_h, canvas_w)

    root: tk.Tk | None = None
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        preview_path = Path(tmp.name)

    try:
        write_grayscale_png(preview_path, display_for_canvas)
        root = tk.Tk()
        root.title(title)
        photo = tk.PhotoImage(file=str(preview_path))

        canvas = tk.Canvas(root, width=canvas_w, height=canvas_h, cursor="crosshair")
        canvas.pack()
        canvas.create_image(0, 0, image=photo, anchor=tk.NW)
        canvas.image = photo

        label = tk.Label(root, text="Click the center point. Press Esc to cancel.")
        label.pack()

        state: dict[str, object] = {"point": None, "marker_ids": []}

        def draw_marker(point_x: float, point_y: float) -> None:
            for marker_id in state["marker_ids"]:
                canvas.delete(marker_id)
            color = "red"
            marker_ids = [
                canvas.create_line(point_x - 12, point_y, point_x + 12, point_y, fill=color, width=2),
                canvas.create_line(point_x, point_y - 12, point_x, point_y + 12, fill=color, width=2),
            ]
            state["marker_ids"] = marker_ids

        def on_click(event: tk.Event) -> None:
            point_x = min(max(event.x, 0), canvas_w - 1)
            point_y = min(max(event.y, 0), canvas_h - 1)
            draw_marker(point_x, point_y)
            state["point"] = (int(round(point_x / scale)), int(round(point_y / scale)))
            root.quit()

        def on_cancel(_: tk.Event | None = None) -> None:
            state["point"] = None
            root.quit()

        canvas.bind("<Button-1>", on_click)
        root.bind("<Escape>", on_cancel)
        root.protocol("WM_DELETE_WINDOW", on_cancel)
        root.mainloop()
    finally:
        if root is not None:
            root.destroy()
        preview_path.unlink(missing_ok=True)

    point = state["point"]
    if point is None:
        raise UserCancelledError("Center selection was cancelled.")
    return validate_center(point, reference_image.shape)


def show_rgb_preview(
    rgb_image: np.ndarray,
    title: str = "TIFF Preview",
    message: str = "Press Enter to continue. Press Esc to cancel.",
) -> None:
    import tkinter as tk

    image_h, image_w, _ = rgb_image.shape
    max_display_width = 1200
    max_display_height = 800
    scale = min(max_display_width / image_w, max_display_height / image_h, 1.0)
    canvas_w = max(1, int(round(image_w * scale)))
    canvas_h = max(1, int(round(image_h * scale)))
    preview_for_canvas = resize_nearest(rgb_image, canvas_h, canvas_w)

    root: tk.Tk | None = None
    state = {"cancelled": False}
    with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as tmp:
        preview_path = Path(tmp.name)

    try:
        write_ppm(preview_path, preview_for_canvas)
        root = tk.Tk()
        root.title(title)
        photo = tk.PhotoImage(file=str(preview_path))

        canvas = tk.Canvas(root, width=canvas_w, height=canvas_h)
        canvas.pack()
        canvas.create_image(0, 0, image=photo, anchor=tk.NW)
        canvas.image = photo

        label = tk.Label(root, text=message, justify=tk.LEFT)
        label.pack()

        def confirm(_: tk.Event | None = None) -> None:
            root.quit()

        def cancel(_: tk.Event | None = None) -> None:
            state["cancelled"] = True
            root.quit()

        root.bind("<Return>", confirm)
        root.bind("<Escape>", cancel)
        root.protocol("WM_DELETE_WINDOW", cancel)
        root.mainloop()
    finally:
        if root is not None:
            root.destroy()
        preview_path.unlink(missing_ok=True)

    if state["cancelled"]:
        raise UserCancelledError("Preview was cancelled.")


def show_side_by_side_preview(
    left_rgb_image: np.ndarray,
    right_rgb_image: np.ndarray,
    title: str = "TIFF Preview",
    message: str = "Press Enter to continue. Press Esc to cancel.",
    left_label: str = "Original",
    right_label: str = "Overlay",
) -> None:
    import tkinter as tk

    if left_rgb_image.shape != right_rgb_image.shape:
        raise ValueError("Side-by-side preview expects images with the same shape.")

    image_h, image_w, _ = left_rgb_image.shape
    gap = 16
    max_display_width = 1100
    max_display_height = 620
    scale = min(max_display_width / (image_w * 2 + gap), max_display_height / image_h, 1.0)
    canvas_w = max(1, int(round(image_w * scale)))
    canvas_h = max(1, int(round(image_h * scale)))

    left_preview = resize_nearest(left_rgb_image, canvas_h, canvas_w)
    right_preview = resize_nearest(right_rgb_image, canvas_h, canvas_w)
    combined = np.full((canvas_h, canvas_w * 2 + gap, 3), 24, dtype=np.uint8)
    combined[:, :canvas_w] = left_preview
    combined[:, canvas_w + gap :] = right_preview

    root: tk.Tk | None = None
    state = {"cancelled": False}
    with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as tmp:
        preview_path = Path(tmp.name)

    try:
        write_ppm(preview_path, combined)
        root = tk.Tk()
        root.title(title)
        photo = tk.PhotoImage(file=str(preview_path))

        labels = tk.Frame(root)
        labels.pack(fill=tk.X, padx=8, pady=(8, 0))
        tk.Label(labels, text=left_label, anchor="center").pack(side=tk.LEFT, expand=True)
        tk.Label(labels, text=right_label, anchor="center").pack(side=tk.LEFT, expand=True)

        viewer = tk.Frame(root)
        viewer.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        canvas = tk.Canvas(
            viewer,
            width=min(combined.shape[1], 950),
            height=min(combined.shape[0], 520),
        )
        canvas.grid(row=0, column=0, sticky="nsew")
        hbar = tk.Scrollbar(viewer, orient=tk.HORIZONTAL, command=canvas.xview)
        hbar.grid(row=1, column=0, sticky="ew")
        vbar = tk.Scrollbar(viewer, orient=tk.VERTICAL, command=canvas.yview)
        vbar.grid(row=0, column=1, sticky="ns")
        viewer.grid_rowconfigure(0, weight=1)
        viewer.grid_columnconfigure(0, weight=1)

        canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set, scrollregion=(0, 0, combined.shape[1], combined.shape[0]))
        canvas.create_image(0, 0, image=photo, anchor=tk.NW)
        canvas.image = photo

        text_frame = tk.Frame(root)
        text_frame.pack(fill=tk.BOTH, expand=False, padx=8, pady=(0, 8))
        text_widget = tk.Text(text_frame, height=10, wrap="word")
        text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        text_scrollbar = tk.Scrollbar(text_frame, orient=tk.VERTICAL, command=text_widget.yview)
        text_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        text_widget.configure(yscrollcommand=text_scrollbar.set)
        text_widget.insert("1.0", message)
        text_widget.configure(state="disabled")

        def confirm(_: tk.Event | None = None) -> None:
            root.quit()

        def cancel(_: tk.Event | None = None) -> None:
            state["cancelled"] = True
            root.quit()

        root.bind("<Return>", confirm)
        root.bind("<Escape>", cancel)
        root.protocol("WM_DELETE_WINDOW", cancel)
        root.mainloop()
    finally:
        if root is not None:
            root.destroy()
        preview_path.unlink(missing_ok=True)

    if state["cancelled"]:
        raise UserCancelledError("Preview was cancelled.")
