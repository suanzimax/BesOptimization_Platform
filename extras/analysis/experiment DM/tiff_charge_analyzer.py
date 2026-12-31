from __future__ import annotations

import argparse
import json
import platform
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional, Sequence, Tuple

import numpy as np


DEFAULT_BACKGROUND_ROI = (0, 4, 50, 50)


class UserCancelledError(Exception):
    pass


@dataclass
class AnalysisResult:
    input_path: str
    data_shape: Tuple[int, ...]
    analysis_shape: Tuple[int, int]
    background_roi: Tuple[int, int, int, int]
    background_mean: float
    clip_negative: bool
    integrated_charge: float


def load_signal_stack(path: Path) -> tuple[np.ndarray, tuple[int, ...]]:
    import tifffile

    raw = tifffile.imread(path)
    original_shape = tuple(int(v) for v in raw.shape)
    signal = _to_signal_stack(np.asarray(raw, dtype=np.float64))
    return signal, original_shape


def _to_signal_stack(data: np.ndarray) -> np.ndarray:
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


def select_roi_interactively(reference_image: np.ndarray) -> tuple[int, int, int, int]:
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
        root.title("Select Background ROI")
        photo = tk.PhotoImage(file=str(preview_path))

        canvas = tk.Canvas(root, width=canvas_w, height=canvas_h, cursor="crosshair")
        canvas.pack()
        canvas.create_image(0, 0, image=photo, anchor=tk.NW)
        canvas.image = photo

        help_label = tk.Label(root, text="Drag to select background ROI, then press Enter. Press Esc to cancel.")
        help_label.pack()

        state: dict[str, float | int | None] = {
            "start_x": None,
            "start_y": None,
            "current_x": None,
            "current_y": None,
            "rect_id": None,
        }
        selection: dict[str, tuple[int, int, int, int] | None] = {"roi": None}

        def clamp_x(value: float) -> float:
            return min(max(value, 0.0), float(canvas_w - 1))

        def clamp_y(value: float) -> float:
            return min(max(value, 0.0), float(canvas_h - 1))

        def redraw_rect() -> None:
            if state["rect_id"] is not None:
                canvas.delete(int(state["rect_id"]))
            if state["start_x"] is None or state["current_x"] is None:
                return
            state["rect_id"] = canvas.create_rectangle(
                state["start_x"],
                state["start_y"],
                state["current_x"],
                state["current_y"],
                outline="lime",
                width=2,
            )

        def on_press(event: tk.Event) -> None:
            state["start_x"] = clamp_x(event.x)
            state["start_y"] = clamp_y(event.y)
            state["current_x"] = state["start_x"]
            state["current_y"] = state["start_y"]
            redraw_rect()

        def on_drag(event: tk.Event) -> None:
            if state["start_x"] is None:
                return
            state["current_x"] = clamp_x(event.x)
            state["current_y"] = clamp_y(event.y)
            redraw_rect()

        def commit_selection(_: tk.Event | None = None) -> None:
            if state["start_x"] is None or state["current_x"] is None:
                return
            x0 = min(float(state["start_x"]), float(state["current_x"]))
            y0 = min(float(state["start_y"]), float(state["current_y"]))
            x1 = max(float(state["start_x"]), float(state["current_x"]))
            y1 = max(float(state["start_y"]), float(state["current_y"]))
            x = int(round(x0 / scale))
            y = int(round(y0 / scale))
            w = int(round((x1 - x0) / scale))
            h = int(round((y1 - y0) / scale))
            selection["roi"] = (x, y, w, h)
            root.quit()

        def cancel_selection(_: tk.Event | None = None) -> None:
            selection["roi"] = None
            root.quit()

        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_drag)
        root.bind("<Return>", commit_selection)
        root.bind("<Escape>", cancel_selection)
        root.protocol("WM_DELETE_WINDOW", cancel_selection)
        root.mainloop()
    finally:
        if root is not None:
            root.destroy()
        preview_path.unlink(missing_ok=True)

    roi = selection["roi"]
    if roi is None:
        raise UserCancelledError("Background ROI selection was cancelled.")
    return parse_roi(roi, reference_image.shape)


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
    scaled = np.clip(scaled * 255.0, 0, 255).astype(np.uint8)
    return scaled


def resize_nearest(image: np.ndarray, target_h: int, target_w: int) -> np.ndarray:
    source_h, source_w = image.shape
    if source_h == target_h and source_w == target_w:
        return image
    y_idx = np.linspace(0, source_h - 1, target_h).astype(np.int32)
    x_idx = np.linspace(0, source_w - 1, target_w).astype(np.int32)
    return image[np.ix_(y_idx, x_idx)]


def write_grayscale_png(path: Path, image: np.ndarray) -> None:
    import zlib

    image_uint8 = np.asarray(image, dtype=np.uint8)
    height, width = image_uint8.shape
    raw = b"".join(b"\x00" + image_uint8[row].tobytes() for row in range(height))
    compressed = zlib.compress(raw)

    def chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return len(data).to_bytes(4, "big") + chunk_type + data + crc.to_bytes(4, "big")

    ihdr = (
        width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + bytes([8, 0, 0, 0, 0])
    )
    png_bytes = b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            chunk(b"IHDR", ihdr),
            chunk(b"IDAT", compressed),
            chunk(b"IEND", b""),
        ]
    )
    path.write_bytes(png_bytes)


def make_preview_rgb(reference_image: np.ndarray, roi: tuple[int, int, int, int]) -> np.ndarray:
    display = normalize_for_display(reference_image)
    rgb = np.repeat(display[..., np.newaxis], 3, axis=2)
    x, y, w, h = roi
    x1 = min(x + w, rgb.shape[1])
    y1 = min(y + h, rgb.shape[0])
    border = max(1, min(rgb.shape[0], rgb.shape[1]) // 256)

    rgb[y:y + border, x:x1] = np.array([0, 255, 0], dtype=np.uint8)
    rgb[max(y1 - border, y):y1, x:x1] = np.array([0, 255, 0], dtype=np.uint8)
    rgb[y:y1, x:x + border] = np.array([0, 255, 0], dtype=np.uint8)
    rgb[y:y1, max(x1 - border, x):x1] = np.array([0, 255, 0], dtype=np.uint8)
    return rgb


def write_ppm(path: Path, image: np.ndarray) -> None:
    rgb = np.asarray(image, dtype=np.uint8)
    height, width, channels = rgb.shape
    if channels != 3:
        raise ValueError("PPM writer expects an RGB image.")
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    path.write_bytes(header + rgb.tobytes())


def show_reference_preview(reference_image: np.ndarray, roi: tuple[int, int, int, int]) -> None:
    import tkinter as tk

    preview_rgb = make_preview_rgb(reference_image, roi)
    image_h, image_w, _ = preview_rgb.shape
    max_display_width = 1200
    max_display_height = 800
    scale = min(max_display_width / image_w, max_display_height / image_h, 1.0)
    canvas_w = max(1, int(round(image_w * scale)))
    canvas_h = max(1, int(round(image_h * scale)))
    state = {"cancelled": False}

    y_idx = np.linspace(0, image_h - 1, canvas_h).astype(np.int32)
    x_idx = np.linspace(0, image_w - 1, canvas_w).astype(np.int32)
    preview_for_canvas = preview_rgb[np.ix_(y_idx, x_idx)]

    root: tk.Tk | None = None
    with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as tmp:
        preview_path = Path(tmp.name)
    try:
        write_ppm(preview_path, preview_for_canvas)
        root = tk.Tk()
        root.title("TIFF Preview")
        photo = tk.PhotoImage(file=str(preview_path))

        canvas = tk.Canvas(root, width=canvas_w, height=canvas_h)
        canvas.pack()
        canvas.create_image(0, 0, image=photo, anchor=tk.NW)
        canvas.image = photo

        x, y, w, h = roi
        label = tk.Label(
            root,
            text=f"Background ROI: x={x}, y={y}, w={w}, h={h}. Press Enter to continue, Esc to cancel.",
        )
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


def compute_charge(
    signal: np.ndarray,
    roi: tuple[int, int, int, int],
    clip_negative: bool = True,
) -> tuple[float, float, np.ndarray]:
    x, y, w, h = roi
    background_region = signal[:, y : y + h, x : x + w]
    background_mean = float(background_region.mean())

    corrected = signal - background_mean
    if clip_negative:
        corrected = np.maximum(corrected, 0.0)

    charge = float(corrected.sum())
    return charge, background_mean, corrected


def save_outputs(
    output_dir: Path,
    result: AnalysisResult,
    reference_image: np.ndarray,
    corrected: np.ndarray,
) -> None:
    import tifffile

    output_dir.mkdir(parents=True, exist_ok=True)

    result_path = output_dir / "analysis_result.json"
    result_path.write_text(json.dumps(asdict(result), ensure_ascii=False, indent=2), encoding="utf-8")

    x, y, w, h = result.background_roi
    preview = make_preview_rgb(reference_image, (x, y, w, h))
    write_ppm(output_dir / "reference_with_roi.ppm", preview)

    corrected_projection = corrected.sum(axis=0)
    tifffile.imwrite(str(output_dir / "corrected_projection.tiff"), corrected_projection.astype(np.float32))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Load a TIFF file, subtract background, and integrate charge.")
    parser.add_argument("input", nargs="?", help="Path to the TIFF file. If omitted, a file picker opens.")
    parser.add_argument(
        "--background-roi",
        nargs=4,
        type=int,
        metavar=("X", "Y", "W", "H"),
        help=(
            "Background ROI in pixels. If omitted, the built-in default ROI is used: "
            f"{DEFAULT_BACKGROUND_ROI[0]} {DEFAULT_BACKGROUND_ROI[1]} "
            f"{DEFAULT_BACKGROUND_ROI[2]} {DEFAULT_BACKGROUND_ROI[3]}"
        ),
    )
    parser.add_argument(
        "--interactive-roi",
        action="store_true",
        help="Ignore the default ROI and select the background ROI interactively.",
    )
    parser.add_argument(
        "--output-dir",
        default="tiff_charge_output",
        help="Directory for JSON and preview outputs. Default: tiff_charge_output",
    )
    parser.add_argument(
        "--no-clip-negative",
        action="store_true",
        help="Disable negative-value clipping after background subtraction.",
    )
    return parser


def resolve_input_path(input_arg: Optional[str], parser: argparse.ArgumentParser) -> Path:
    if input_arg:
        input_path = Path(input_arg).expanduser().resolve()
        if not input_path.exists():
            parser.error(f"Input TIFF does not exist: {input_path}")
        if not input_path.is_file():
            parser.error(f"Input path is not a file: {input_path}")
        return input_path

    if platform.system() == "Darwin":
        script = (
            'POSIX path of (choose file with prompt "Select TIFF File" '
            'of type {"tif", "tiff"})'
        )
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            selected = result.stdout.strip()
            if not selected:
                parser.error(
                    "No input TIFF was selected. Pass a TIFF path explicitly, for example: "
                    "python tiff_charge_analyzer.py your_file.tiff"
                )
            return Path(selected).expanduser().resolve()
        if "User canceled" in result.stderr:
            parser.error(
                "No input TIFF was selected. Pass a TIFF path explicitly, for example: "
                "python tiff_charge_analyzer.py your_file.tiff"
            )

    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:
        parser.error(
            "No input TIFF was provided, and the file picker is unavailable. "
            "Pass a TIFF path explicitly, for example: python tiff_charge_analyzer.py your_file.tiff "
            f"(picker import failed: {exc})"
        )

    root = tk.Tk()
    root.withdraw()
    root.update()
    selected = filedialog.askopenfilename(
        title="Select TIFF File",
        filetypes=[
            ("TIFF files", "*.tif *.tiff"),
            ("All files", "*.*"),
        ],
    )
    root.destroy()

    if not selected:
        raise UserCancelledError("TIFF file selection was cancelled.")

    return Path(selected).expanduser().resolve()


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    try:
        input_path = resolve_input_path(args.input, parser)
        signal, original_shape = load_signal_stack(input_path)
        reference_image = make_reference_image(signal)

        if args.background_roi is not None:
            roi = parse_roi(args.background_roi, reference_image.shape)
        elif args.interactive_roi:
            roi = select_roi_interactively(reference_image)
        else:
            roi = parse_roi(DEFAULT_BACKGROUND_ROI, reference_image.shape)

        if not args.interactive_roi:
            show_reference_preview(reference_image, roi)

        clip_negative = not args.no_clip_negative
        charge, background_mean, corrected = compute_charge(signal, roi, clip_negative=clip_negative)

        result = AnalysisResult(
            input_path=str(input_path),
            data_shape=original_shape,
            analysis_shape=tuple(int(v) for v in reference_image.shape),
            background_roi=roi,
            background_mean=background_mean,
            clip_negative=clip_negative,
            integrated_charge=charge,
        )

        save_outputs(Path(args.output_dir), result, reference_image, corrected)
    except UserCancelledError as exc:
        print(str(exc))
        return

    print(f"Input TIFF: {input_path}")
    print(f"Original data shape: {original_shape}")
    print(f"Analysis image shape: {reference_image.shape}")
    print(f"Background ROI: x={roi[0]}, y={roi[1]}, w={roi[2]}, h={roi[3]}")
    print(f"Background mean: {background_mean:.6f}")
    print(f"Integrated charge: {charge:.6f}")
    print(f"Outputs written to: {Path(args.output_dir).resolve()}")


if __name__ == "__main__":
    main()
