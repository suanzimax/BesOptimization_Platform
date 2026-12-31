from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from openpyxl import Workbook

from tiff_charge_analyzer import select_roi_interactively
from tiff_cross_circle_analyzer import (
    DEFAULT_CIRCLE_RADIUS,
    compute_background_subtracted_signal,
    detect_cross_near_center,
    integrate_with_circle,
    make_circle_mask,
    make_corner_rois,
    resolve_center,
)
from tiff_tools_common import (
    DEFAULT_BACKGROUND_ROI,
    DEFAULT_CENTER_CONFIG_PATH,
    UserCancelledError,
    load_signal_stack,
    make_reference_image,
    parse_roi,
)


@dataclass
class BatchRow:
    filename: str
    integrated_charge: float
    background_mean: float
    selected_background_region: str
    cross_status: str
    note: str
    center_x: int
    center_y: int


def iter_tiff_files(input_dir: Path) -> list[Path]:
    files = sorted(
        path for path in input_dir.iterdir() if path.is_file() and path.suffix.lower() in {".tif", ".tiff"}
    )
    if not files:
        raise ValueError(f"No TIFF files were found in {input_dir}")
    return files


def choose_background_base_roi(
    first_file: Path,
    background_roi: Optional[Sequence[int]],
    interactive_roi: bool,
) -> tuple[tuple[int, int, int, int], tuple[int, int], tuple[int, ...]]:
    signal, original_shape = load_signal_stack(first_file)
    reference_image = make_reference_image(signal)

    if background_roi is not None:
        base_roi = parse_roi(background_roi, reference_image.shape)
    elif interactive_roi:
        base_roi = select_roi_interactively(reference_image)
    else:
        base_roi = parse_roi(DEFAULT_BACKGROUND_ROI, reference_image.shape)

    return base_roi, reference_image.shape, original_shape


def analyze_batch(
    files: Sequence[Path],
    base_roi: tuple[int, int, int, int],
    expected_center: tuple[int, int],
    circle_radius: int,
    search_radius: int,
    line_score_threshold: float,
    clip_negative: bool,
) -> list[BatchRow]:
    rows: list[BatchRow] = []

    for path in files:
        signal, _ = load_signal_stack(path)
        reference_image = make_reference_image(signal)
        background_rois = make_corner_rois(base_roi, reference_image.shape)
        background_mean, selected_background_region, _, corrected_signal = compute_background_subtracted_signal(
            signal,
            background_rois,
            clip_negative=clip_negative,
        )
        corrected_reference = corrected_signal.mean(axis=0)
        cross_result = detect_cross_near_center(
            corrected_reference,
            expected_center=expected_center,
            search_radius=search_radius,
            line_score_threshold=line_score_threshold,
        )
        circle_mask = make_circle_mask(reference_image.shape, cross_result.center_x, cross_result.center_y, circle_radius)
        charge = integrate_with_circle(corrected_signal, circle_mask)
        note = "" if cross_result.status == "cross" else "不正常"

        rows.append(
            BatchRow(
                filename=path.name,
                integrated_charge=charge,
                background_mean=background_mean,
                selected_background_region=selected_background_region,
                cross_status=cross_result.status,
                note=note,
                center_x=cross_result.center_x,
                center_y=cross_result.center_y,
            )
        )

    return rows


def export_excel(rows: Sequence[BatchRow], output_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Integrated Charge"
    sheet.append(
        [
            "filename",
            "Integrated charge",
            "Background mean used",
            "Selected background region",
            "Cross status",
            "Note",
            "Center X",
            "Center Y",
        ]
    )

    for row in rows:
        sheet.append(
            [
                row.filename,
                row.integrated_charge,
                row.background_mean,
                row.selected_background_region,
                row.cross_status,
                row.note,
                row.center_x,
                row.center_y,
            ]
        )

    for column, width in {
        "A": 24,
        "B": 22,
        "C": 22,
        "D": 26,
        "E": 18,
        "F": 14,
        "G": 12,
        "H": 12,
    }.items():
        sheet.column_dimensions[column].width = width

    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(output_path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Batch process TIFF files using the same charge logic as tiff_cross_circle_analyzer.py and export to Excel."
    )
    parser.add_argument("--input-dir", default="144", help="Directory containing TIFF files. Default: SX")
    parser.add_argument(
        "--background-roi",
        nargs=4,
        type=int,
        metavar=("X", "Y", "W", "H"),
        help=(
            "Base background ROI in pixels. It is mirrored to all four corners. "
            f"Default: {DEFAULT_BACKGROUND_ROI[0]} {DEFAULT_BACKGROUND_ROI[1]} "
            f"{DEFAULT_BACKGROUND_ROI[2]} {DEFAULT_BACKGROUND_ROI[3]}"
        ),
    )
    parser.add_argument(
        "--interactive-roi",
        action="store_true",
        help="Select the base background ROI interactively on the first TIFF file.",
    )
    parser.add_argument(
        "--output-excel",
        default="tiff_charge_output/SX_integrated_charge.xlsx",
        help="Excel output path. Default: tiff_charge_output/SX_integrated_charge.xlsx",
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
        help="Force an interactive center re-selection on the first TIFF file and save it.",
    )
    parser.add_argument(
        "--center-config",
        default=str(DEFAULT_CENTER_CONFIG_PATH),
        help=f"Path to the saved center config. Default: {DEFAULT_CENTER_CONFIG_PATH}",
    )
    parser.add_argument(
        "--search-radius",
        type=int,
        default=32,
        help="Search radius around the saved center for cross status detection. Default: 32",
    )
    parser.add_argument(
        "--line-score-threshold",
        type=float,
        default=8.0,
        help="Minimum score to count a horizontal/vertical line as detected. Default: 8.0",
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

    input_dir = Path(args.input_dir).expanduser().resolve()
    if not input_dir.exists():
        parser.error(f"Input directory does not exist: {input_dir}")
    if not input_dir.is_dir():
        parser.error(f"Input path is not a directory: {input_dir}")

    try:
        files = iter_tiff_files(input_dir)
        base_roi, analysis_shape, first_shape = choose_background_base_roi(
            files[0],
            args.background_roi,
            args.interactive_roi,
        )
        first_signal, _ = load_signal_stack(files[0])
        first_reference = make_reference_image(first_signal)
        center_config = Path(args.center_config).expanduser().resolve()
        input_center = tuple(args.center) if args.center is not None else None
        expected_center = resolve_center(first_reference, input_center, args.set_center, center_config)

        rows = analyze_batch(
            files,
            base_roi=base_roi,
            expected_center=expected_center,
            circle_radius=args.circle_radius,
            search_radius=args.search_radius,
            line_score_threshold=args.line_score_threshold,
            clip_negative=not args.no_clip_negative,
        )
        output_excel = Path(args.output_excel).expanduser().resolve()
        export_excel(rows, output_excel)
    except UserCancelledError as exc:
        print(str(exc))
        return

    print(f"Processed files: {len(rows)}")
    print(f"First TIFF shape: {first_shape}")
    print(f"Analysis image shape: {analysis_shape}")
    print(f"Base background ROI: x={base_roi[0]}, y={base_roi[1]}, w={base_roi[2]}, h={base_roi[3]}")
    print(f"Expected center: x={expected_center[0]}, y={expected_center[1]}")
    print(f"Circle radius: {args.circle_radius}")
    print(f"Excel output: {output_excel}")


if __name__ == "__main__":
    main()
