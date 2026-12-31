from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import sys
from contextlib import redirect_stdout,redirect_stderr
from tiff_tools_common import (
    DEFAULT_BACKGROUND_ROI,
    DEFAULT_CENTER_CONFIG_PATH,
    UserCancelledError,
    draw_circle,
    draw_horizontal_line,
    draw_rectangle,
    draw_text_block,
    draw_vertical_line,
    load_saved_center,
    load_signal_stack,
    make_reference_image,
    make_rgb_overlay,
    parse_roi,
    resolve_input_path,
    save_center,
    select_point_interactively,
    show_side_by_side_preview,
    validate_center,
    write_ppm,
)


DEFAULT_CIRCLE_RADIUS = 60
DEFAULT_CENTER_SEARCH_RADIUS = 32
DEFAULT_LINE_HALF_WIDTH = 2
DEFAULT_LINE_SCORE_THRESHOLD = 8.0


@dataclass
class CrossDetectionResult:
    status: str
    quality: str
    expected_center_x: int
    expected_center_y: int
    center_x: int
    center_y: int
    horizontal_score: float
    vertical_score: float
    horizontal_offset: int
    vertical_offset: int
    horizontal_detected: bool
    vertical_detected: bool


@dataclass
class AnalysisResult:
    input_path: str
    data_shape: tuple[int, ...]
    analysis_shape: tuple[int, int]
    background_rois: dict[str, tuple[int, int, int, int]]
    background_means: dict[str, float]
    selected_background_region: str
    background_mean: float
    clip_negative: bool
    circle_radius: int
    circle_pixel_count: int
    cross_detection: dict[str, object]
    integrated_charge: float


def make_corner_rois(base_roi: tuple[int, int, int, int], image_shape: tuple[int, int]) -> dict[str, tuple[int, int, int, int]]:
    x, y, w, h = base_roi
    height, width = image_shape
    return {
        "top_left": (x, y, w, h),
        "top_right": (width - x - w, y, w, h),
        "bottom_left": (x, height - y - h, w, h),
        "bottom_right": (width - x - w, height - y - h, w, h),
    }


def compute_background_subtracted_signal(
    signal: np.ndarray,
    background_rois: dict[str, tuple[int, int, int, int]],
    clip_negative: bool = True,
) -> tuple[float, str, dict[str, float], np.ndarray]:
    background_means: dict[str, float] = {}
    for name, roi in background_rois.items():
        x, y, w, h = roi
        background_region = signal[:, y : y + h, x : x + w]
        background_means[name] = float(background_region.mean())

    selected_region = min(background_means, key=background_means.get)
    background_mean = background_means[selected_region]
    corrected = signal - background_mean
    if clip_negative:
        corrected = np.maximum(corrected, 0.0)
    return background_mean, selected_region, background_means, corrected


def _best_band_score_near_index(
    image: np.ndarray,
    axis: int,
    expected_index: int,
    band_half_width: int,
    search_radius: int,
) -> tuple[float, int]:
    local_mean = float(image.mean())
    best_score = float("-inf")
    best_index = expected_index
    for offset in range(-search_radius, search_radius + 1):
        idx = expected_index + offset
        if idx < 0 or idx >= image.shape[axis]:
            continue
        start = max(0, idx - band_half_width)
        stop = min(image.shape[axis], idx + band_half_width + 1)
        if axis == 0:
            score = float(image[start:stop, :].mean() - local_mean)
        else:
            score = float(image[:, start:stop].mean() - local_mean)
        if score > best_score:
            best_score = score
            best_index = idx
    return best_score, best_index


def detect_cross_near_center(
    corrected_reference: np.ndarray,
    expected_center: tuple[int, int],
    search_radius: int = DEFAULT_CENTER_SEARCH_RADIUS,
    line_half_width: int = DEFAULT_LINE_HALF_WIDTH,
    line_score_threshold: float = DEFAULT_LINE_SCORE_THRESHOLD,
) -> CrossDetectionResult:
    expected_center_x, expected_center_y = validate_center(expected_center, corrected_reference.shape)
    horizontal_score, best_y = _best_band_score_near_index(
        corrected_reference,
        axis=0,
        expected_index=expected_center_y,
        band_half_width=line_half_width,
        search_radius=search_radius,
    )
    vertical_score, best_x = _best_band_score_near_index(
        corrected_reference,
        axis=1,
        expected_index=expected_center_x,
        band_half_width=line_half_width,
        search_radius=search_radius,
    )

    horizontal_detected = horizontal_score >= line_score_threshold
    vertical_detected = vertical_score >= line_score_threshold

    if horizontal_detected and vertical_detected:
        status = "cross"
        quality = "ok"
    elif horizontal_detected:
        status = "horizontal_only"
        quality = "problem"
    elif vertical_detected:
        status = "vertical_only"
        quality = "problem"
    else:
        status = "none"
        quality = "none"

    return CrossDetectionResult(
        status=status,
        quality=quality,
        expected_center_x=int(expected_center_x),
        expected_center_y=int(expected_center_y),
        center_x=int(expected_center_x),
        center_y=int(expected_center_y),
        horizontal_score=float(horizontal_score),
        vertical_score=float(vertical_score),
        horizontal_offset=int(best_y - expected_center_y),
        vertical_offset=int(best_x - expected_center_x),
        horizontal_detected=horizontal_detected,
        vertical_detected=vertical_detected,
    )


def make_circle_mask(image_shape: tuple[int, int], center_x: int, center_y: int, radius: int) -> np.ndarray:
    yy, xx = np.ogrid[: image_shape[0], : image_shape[1]]
    return (xx - center_x) ** 2 + (yy - center_y) ** 2 <= radius ** 2


def integrate_with_circle(corrected_signal: np.ndarray, mask: np.ndarray) -> float:
    return float(corrected_signal[:, mask].sum())


def resolve_center(
    reference_image: np.ndarray,
    input_center: Optional[tuple[int, int]],
    set_center: bool,
    center_config: Path,
) -> tuple[int, int]:
    if input_center is not None:
        center = validate_center(input_center, reference_image.shape)
        save_center(center[0], center[1], center_config)
        return center

    saved_center = load_saved_center(center_config)
    if saved_center is not None and not set_center:
        return validate_center(saved_center, reference_image.shape)

    center = select_point_interactively(reference_image, title="Select Saved Center")
    save_center(center[0], center[1], center_config)
    return center


def make_analysis_preview(
    reference_image: np.ndarray,
    background_rois: dict[str, tuple[int, int, int, int]],
    selected_background_region: str,
    cross_result: CrossDetectionResult,
    circle_radius: int,
) -> np.ndarray:
    rgb = make_rgb_overlay(reference_image)
    for name, roi in background_rois.items():
        color = (0, 255, 0) if name == selected_background_region else (0, 160, 255)
        draw_rectangle(rgb, roi, color, thickness=2)
        label_x = min(max(roi[0] + 4, 0), max(rgb.shape[1] - 120, 0))
        label_y = max(roi[1] + 4, 0)
        draw_text_block(rgb, label_x, label_y, name, color, scale=2)
    draw_circle(rgb, cross_result.center_x, cross_result.center_y, circle_radius, (255, 64, 64), thickness=3)

    draw_horizontal_line(rgb, cross_result.expected_center_y, (180, 180, 180), thickness=1)
    draw_vertical_line(rgb, cross_result.expected_center_x, (180, 180, 180), thickness=1)

    if cross_result.horizontal_detected:
        draw_horizontal_line(rgb, cross_result.center_y, (255, 255, 0), thickness=1)
    if cross_result.vertical_detected:
        draw_vertical_line(rgb, cross_result.center_x, (0, 255, 255), thickness=1)

    marker_half_size = 10
    x = cross_result.center_x
    y = cross_result.center_y
    y0 = max(0, y - marker_half_size)
    y1 = min(rgb.shape[0], y + marker_half_size + 1)
    x0 = max(0, x - marker_half_size)
    x1 = min(rgb.shape[1], x + marker_half_size + 1)
    rgb[y0:y1, max(0, x - 1):min(rgb.shape[1], x + 2)] = (255, 0, 255)
    rgb[max(0, y - 1):min(rgb.shape[0], y + 2), x0:x1] = (255, 0, 255)
    return rgb


def save_outputs(
    output_dir: Path,
    result: AnalysisResult,
    corrected_signal: np.ndarray,
    preview: np.ndarray,
) -> None:
    import tifffile

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "analysis_result.json").write_text(
        json.dumps(asdict(result), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    write_ppm(output_dir / "analysis_preview.ppm", preview)
    corrected_projection = corrected_signal.sum(axis=0).astype(np.float32)
    tifffile.imwrite(str(output_dir / "corrected_projection.tiff"), corrected_projection)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Use a saved center to detect a bright cross, apply a fixed-radius circle, subtract background, and integrate."
    )
    parser.add_argument("input", nargs="?", help="Path to the TIFF file. If omitted, a file picker opens.")
    parser.add_argument(
        "--background-roi",
        nargs=4,
        type=int,
        metavar=("X", "Y", "W", "H"),
        help="Background ROI in pixels. Default uses the built-in ROI.",
    )
    parser.add_argument(
        "--output-dir",
        default="tiff_cross_circle_output",
        help="Directory for JSON and preview outputs. Default: tiff_cross_circle_output",
    )
    parser.add_argument(
        "--circle-radius",
        type=int,
        default=DEFAULT_CIRCLE_RADIUS,
        help=f"Circle radius in pixels. Default: {DEFAULT_CIRCLE_RADIUS}",
    )
    parser.add_argument(
        "--center",
        nargs=2,
        type=int,
        metavar=("X", "Y"),
        help="Override the saved center with explicit coordinates and save them for later.",
    )
    parser.add_argument(
        "--set-center",
        action="store_true",
        help="Force an interactive center re-selection and save it.",
    )
    parser.add_argument(
        "--center-config",
        default=str(DEFAULT_CENTER_CONFIG_PATH),
        help=f"Path to the saved center config. Default: {DEFAULT_CENTER_CONFIG_PATH}",
    )
    parser.add_argument(
        "--search-radius",
        type=int,
        default=DEFAULT_CENTER_SEARCH_RADIUS,
        help=f"Search radius around the saved center. Default: {DEFAULT_CENTER_SEARCH_RADIUS}",
    )
    parser.add_argument(
        "--line-score-threshold",
        type=float,
        default=DEFAULT_LINE_SCORE_THRESHOLD,
        help=f"Minimum score to count a horizontal/vertical line as detected. Default: {DEFAULT_LINE_SCORE_THRESHOLD}",
    )
    parser.add_argument(
        "--no-clip-negative",
        action="store_true",
        help="Disable negative-value clipping after background subtraction.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / "run.log"

    class Tee:
        def __init__(self, *files):
            self.files = files

        def write(self, data):
            for f in self.files:
                f.write(data)
                f.flush()

        def flush(self):
            for f in self.files:
                f.flush()

    with log_path.open("a", encoding="utf-8") as log_file:
        tee_out = Tee(sys.stdout, log_file)
        tee_err = Tee(sys.stderr, log_file)

        with redirect_stdout(tee_out), redirect_stderr(tee_err):
            try:
                input_path = resolve_input_path(args.input, parser)
                signal, original_shape = load_signal_stack(input_path)
                reference_image = make_reference_image(signal)
                base_roi = parse_roi(args.background_roi or DEFAULT_BACKGROUND_ROI, reference_image.shape)
                background_rois = make_corner_rois(base_roi, reference_image.shape)

                center_config = Path(args.center_config).expanduser().resolve()
                input_center = tuple(args.center) if args.center is not None else None
                expected_center = resolve_center(reference_image, input_center, args.set_center, center_config)

                clip_negative = not args.no_clip_negative
                background_mean, selected_background_region, background_means, corrected_signal = compute_background_subtracted_signal(
                    signal,
                    background_rois,
                    clip_negative=clip_negative,
                )

                corrected_reference = corrected_signal.mean(axis=0)
                cross_result = detect_cross_near_center(
                    corrected_reference,
                    expected_center=expected_center,
                    search_radius=args.search_radius,
                    line_score_threshold=args.line_score_threshold,
                )

                circle_mask = make_circle_mask(reference_image.shape, cross_result.center_x, cross_result.center_y, args.circle_radius)
                charge = integrate_with_circle(corrected_signal, circle_mask)

                result = AnalysisResult(
                    input_path=str(input_path),
                    data_shape=original_shape,
                    analysis_shape=tuple(int(v) for v in reference_image.shape),
                    background_rois=background_rois,
                    background_means=background_means,
                    selected_background_region=selected_background_region,
                    background_mean=background_mean,
                    clip_negative=clip_negative,
                    circle_radius=int(args.circle_radius),
                    circle_pixel_count=int(circle_mask.sum()),
                    cross_detection=asdict(cross_result),
                    integrated_charge=charge,
                )

                original_preview = make_rgb_overlay(reference_image)
                preview = make_analysis_preview(
                    reference_image,
                    background_rois,
                    selected_background_region,
                    cross_result,
                    args.circle_radius,
                )

                show_side_by_side_preview(
                    original_preview,
                    preview,
                    title=f"Analysis Preview: {input_path.name}",
                    message="Press Enter to accept and continue, or Esc to cancel.",
                    left_label="Original",
                    right_label="Overlay",
                )

                save_outputs(Path(args.output_dir), result, corrected_signal, preview)

            except UserCancelledError as exc:
                print(str(exc))
                return

            # ✅ 所有 print 必须在这里（在 with 里面）
            print(f"Input TIFF: {input_path}")
            print(f"Original data shape: {original_shape}")
            print(f"Analysis image shape: {reference_image.shape}")

            for name in ("top_left", "top_right", "bottom_left", "bottom_right"):
                roi = background_rois[name]
                print(
                    f"Background ROI {name}: x={roi[0]}, y={roi[1]}, w={roi[2]}, h={roi[3]}, "
                    f"mean={background_means[name]:.6f}"
                )

            print(f"Selected background region: {selected_background_region}")
            print(f"Background mean used: {background_mean:.6f}")

            print(
                f"Saved/expected center: x={cross_result.expected_center_x}, y={cross_result.expected_center_y} "
                f"(config: {center_config})"
            )

            print(
                f"Cross status: {cross_result.status} ({cross_result.quality}), "
                f"horizontal score={cross_result.horizontal_score:.3f}, vertical score={cross_result.vertical_score:.3f}"
            )

            print(f"Circle center used for integration: x={cross_result.center_x}, y={cross_result.center_y}")
            print(f"Circle radius: {args.circle_radius}")
            print(f"Integrated charge inside circle: {charge:.6f}")
            print(f"Outputs written to: {Path(args.output_dir).resolve()}")


if __name__ == "__main__":
    main()
