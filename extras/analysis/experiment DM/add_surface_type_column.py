from __future__ import annotations

import argparse
import csv
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


def load_surface_type_mapping(reference_file: Path) -> dict[str, object]:
    with reference_file.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Reference text is empty: {reference_file}")

        required_columns = {"发次", "面型"}
        missing_columns = required_columns - set(reader.fieldnames)
        if missing_columns:
            raise ValueError(
                f"Reference text must contain columns {sorted(required_columns)}: {reference_file}"
            )

        mapping: dict[str, object] = {}
        for row in reader:
            batch_value = (row.get("发次") or "").strip()
            surface_value = (row.get("面型") or "").strip()
            if not batch_value or not surface_value:
                continue
            mapping[f"{batch_value}.tif"] = surface_value

    return mapping


def apply_surface_type_column(target_excel: Path, mapping: dict[str, object]) -> tuple[int, list[str]]:
    workbook = load_workbook(target_excel)
    sheet = workbook.active

    header = [cell.value for cell in sheet[1]]
    try:
        filename_idx = header.index("filename") + 1
    except ValueError as exc:
        raise ValueError(f"Target workbook must contain a 'filename' column: {target_excel}") from exc

    if "面型" in header:
        surface_idx = header.index("面型") + 1
    else:
        surface_idx = len(header) + 1
        sheet.cell(row=1, column=surface_idx, value="面型")

    updated = 0
    missing: list[str] = []
    for row_idx in range(2, sheet.max_row + 1):
        filename = sheet.cell(row=row_idx, column=filename_idx).value
        if filename is None:
            continue
        key = str(filename)
        if key not in mapping:
            missing.append(key)
            continue
        sheet.cell(row=row_idx, column=surface_idx, value=mapping[key])
        updated += 1

    sheet.column_dimensions[get_column_letter(surface_idx)].width = 12
    workbook.save(target_excel)
    return updated, missing


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Add the 面型 column to SX_integrated_charge.xlsx using filename mappings from a text table.")
    parser.add_argument(
        "--target-excel",
        default="tiff_charge_output/SX_integrated_charge.xlsx",
        help="Workbook to update. Default: tiff_charge_output/SX_integrated_charge.xlsx",
    )
    parser.add_argument(
        "--reference-file",
        default="新建 文本文档.txt",
        help="Reference text containing 发次 -> 面型 mapping. Default: 新建 文本文档.txt",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    target_excel = Path(args.target_excel).expanduser().resolve()
    reference_file = Path(args.reference_file).expanduser().resolve()

    if not target_excel.exists():
        parser.error(f"Target workbook does not exist: {target_excel}")
    if not reference_file.exists():
        parser.error(f"Reference file does not exist: {reference_file}")

    mapping = load_surface_type_mapping(reference_file)
    updated, missing = apply_surface_type_column(target_excel, mapping)

    print(f"Updated rows: {updated}")
    print(f"Missing mappings: {len(missing)}")
    if missing:
        print(f"First missing filenames: {missing[:10]}")
    print(f"Target workbook: {target_excel}")
    print(f"Reference file: {reference_file}")


if __name__ == "__main__":
    main()
