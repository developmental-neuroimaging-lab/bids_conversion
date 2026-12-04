#!/usr/bin/env python3
"""Create a Calgary PACS DICOM ZIP filename inventory by BIDS session."""

import argparse
import csv
import re
import shutil
import zipfile
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from pydicom import dcmread
from pydicom.multival import MultiValue


SEQUENCE_PREFIX_RE = re.compile(r"^\d+-")
SESSION_RE = re.compile(r"^ses-[A-Za-z0-9]+$")


def session_sort_key(session: str) -> tuple:
    parts = re.split(r"(\d+)", session)
    return tuple((0, int(part)) if part.isdigit() else (1, part.lower())
                 for part in parts)


def normalize_archive_name(filename: str) -> str:
    stem = filename[:-4] if filename.lower().endswith(".zip") else filename
    return SEQUENCE_PREFIX_RE.sub("", stem, count=1)


def natural_sort_key(value: str) -> tuple:
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in re.split(r"(\d+)", value)
    )


def read_mapping(mapping_path: Path) -> list[dict[str, str]]:
    rows = []
    with mapping_path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        required = {"Subject Folder", "Original Folder Name", "Sorted Folder Name"}
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(
                f"Mapping file is missing required columns: {sorted(missing)}"
            )
        for row in reader:
            rows.append({
                "subject_folder": row["Subject Folder"].strip(),
                "original_folder": row["Original Folder Name"].strip(),
                "session": row["Sorted Folder Name"].strip(),
            })
    return rows


def build_inventory(
    studies_root: Path,
    mapping_rows: list[dict[str, str]],
) -> tuple[dict[str, dict[str, dict[str, set[str]]]], list[dict[str, str]]]:
    inventory = defaultdict(lambda: defaultdict(lambda: {
        "pacs_folders": set(),
        "subject_folders": set(),
    }))
    missing_rows = []

    for mapping in mapping_rows:
        original_folder = mapping["original_folder"]
        session = mapping["session"]
        subject_folder = mapping["subject_folder"]

        if not original_folder:
            continue

        pacs_folder = studies_root / original_folder
        if not pacs_folder.is_dir():
            missing_rows.append({
                **mapping,
                "reason": "PACS folder not found",
            })
            continue

        if not SESSION_RE.fullmatch(session):
            continue

        archives = sorted(
            (path for path in pacs_folder.iterdir()
             if path.is_file() and path.suffix.lower() == ".zip"),
            key=lambda path: natural_sort_key(path.name),
        )
        for archive in archives:
            filename = normalize_archive_name(archive.name)
            entry = inventory[session][filename]
            entry["pacs_folders"].add(original_folder)
            if subject_folder:
                entry["subject_folders"].add(subject_folder)

    return inventory, missing_rows


def set_text_column_widths(ws, widths: dict[str, float]) -> None:
    for column, width in widths.items():
        ws.column_dimensions[column].width = width


def write_workbook(
    output_path: Path,
    inventory: dict[str, dict[str, dict[str, set[str]]]],
    missing_rows: list[dict[str, str]],
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    workbook.remove(workbook.active)

    sessions = sorted(inventory, key=session_sort_key)
    for session in sessions:
        ws = workbook.create_sheet(title=session)
        headers = [
            "filename",
            "example PACS source folders",
            "subject folders",
            "session",
        ]
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)

        for filename in sorted(inventory[session], key=natural_sort_key):
            entry = inventory[session][filename]
            ws.append([
                filename,
                ", ".join(sorted(entry["pacs_folders"], key=natural_sort_key)),
                ", ".join(sorted(entry["subject_folders"], key=natural_sort_key)),
                session,
            ])

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        set_text_column_widths(ws, {
            "A": 52,
            "B": 85,
            "C": 75,
            "D": 12,
        })

    missing_ws = workbook.create_sheet(title="Missing_Folders")
    missing_headers = [
        "PACS original folder name",
        "session",
        "subject folder",
        "reason",
    ]
    missing_ws.append(missing_headers)
    for cell in missing_ws[1]:
        cell.font = Font(bold=True)

    for row in sorted(
        missing_rows,
        key=lambda item: (
            item["session"],
            natural_sort_key(item["original_folder"]),
        ),
    ):
        missing_ws.append([
            row["original_folder"],
            row["session"],
            row["subject_folder"],
            row["reason"],
        ])

    missing_ws.freeze_panes = "A2"
    missing_ws.auto_filter.ref = missing_ws.dimensions
    set_text_column_widths(missing_ws, {
        "A": 52,
        "B": 18,
        "C": 50,
        "D": 24,
    })

    workbook.save(output_path)


def validate_output(output_path: Path) -> None:
    workbook = load_workbook(output_path, read_only=True)
    print(f"Validated workbook sheets: {workbook.sheetnames}")
    for sheet_name in workbook.sheetnames:
        sheet = workbook[sheet_name]
        print(f"{sheet_name}: {sheet.max_row - 1} data rows")
    workbook.close()


METADATA_FIELDS = [
    "SeriesDescription",
    "ScanOptions",
    "ImageType",
    "AcquisitionMatrix",
]


EXTRA_COLUMNS = [
    "DicomExamplePACSFolder",
    "DicomExampleZIP",
    "ExtractedDICOMCount",
] + METADATA_FIELDS


def safe_folder_name(value: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip() or "unnamed"


def format_metadata_value(value) -> str:
    if isinstance(value, MultiValue) or isinstance(value, (list, tuple)):
        return "\\".join(str(item) for item in value)
    if hasattr(value, "original_string"):
        return str(value.original_string)
    return str(value).replace("\n", " ").strip()


def summarize_field(ds_values: set[str]) -> str:
    if not ds_values:
        return ""
    values = sorted(ds_values, key=natural_sort_key)
    return "; ".join(values)


def find_matching_archive(
    filename: str,
    studies_root: Path,
    mapping_rows: list[dict[str, str]],
    session: str,
) -> tuple[Path | None, str | None]:
    for mapping in sorted(
        mapping_rows,
        key=lambda row: natural_sort_key(row["subject_folder"]),
    ):
        if mapping["session"] != session:
            continue
        pacs_folder = studies_root / mapping["original_folder"]
        if not pacs_folder.is_dir():
            continue
        for archive in sorted(
            (
                path for path in pacs_folder.iterdir()
                if path.is_file() and path.suffix.lower() == ".zip"
            ),
            key=lambda path: natural_sort_key(path.name),
        ):
            if normalize_archive_name(archive.name) == filename:
                return archive, mapping["original_folder"]
    return None, None


def extract_metadata(files: list[Path]) -> dict[str, str]:
    values = {field: set() for field in METADATA_FIELDS}
    dicom_count = 0

    for path in files:
        try:
            ds = dcmread(path, stop_before_pixels=True, force=True)
        except Exception:
            continue
        dicom_count += 1
        for field in METADATA_FIELDS:
            if field == "DiffusionBValue":
                element = ds.get((0x0018, 0x9087))
            elif field == "DiffusionGradientOrientation":
                element = ds.get((0x0018, 0x9089))
            else:
                element = ds.get(field)
            if element is None:
                continue
            value = format_metadata_value(element.value if hasattr(element, "value") else element)
            if value:
                values[field].add(value)

    summary = {"ExtractedDICOMCount": str(dicom_count)}
    for field in METADATA_FIELDS:
        summary[field] = summarize_field(values[field])
    return summary


def enrich_session_workbook(
    workbook_path: Path,
    studies_root: Path,
    mapping_rows: list[dict[str, str]],
    sample_root: Path,
    session: str,
) -> dict[str, int]:
    workbook = load_workbook(workbook_path)
    if session not in workbook.sheetnames:
        workbook.close()
        raise ValueError(f"Workbook does not contain a {session} sheet")

    ws = workbook[session]
    headers = [cell.value for cell in ws[1]]
    for column_name in EXTRA_COLUMNS:
        if column_name not in headers:
            headers.append(column_name)
            ws.cell(row=1, column=len(headers), value=column_name)
            ws.cell(row=1, column=len(headers)).font = Font(bold=True)
    column_numbers = {name: headers.index(name) + 1 for name in EXTRA_COLUMNS}

    result = {"samples": 0, "missing": 0, "dicoms": 0}
    sample_root.mkdir(parents=True, exist_ok=True)

    for row_number in range(2, ws.max_row + 1):
        filename = ws.cell(row=row_number, column=1).value
        if not filename:
            continue

        archive, pacs_folder = find_matching_archive(
            str(filename),
            studies_root,
            mapping_rows,
            session,
        )
        folder = sample_root / session / safe_folder_name(str(filename))
        if archive is None or pacs_folder is None:
            ws.cell(row=row_number, column=column_numbers["DicomExamplePACSFolder"], value="")
            ws.cell(row=row_number, column=column_numbers["DicomExampleZIP"], value="NOT FOUND")
            ws.cell(row=row_number, column=column_numbers["ExtractedDICOMCount"], value="0")
            for field in METADATA_FIELDS:
                ws.cell(row=row_number, column=column_numbers[field], value="")
            result["missing"] += 1
            continue

        folder.mkdir(parents=True, exist_ok=True)
        copied_zip = folder / archive.name
        if not copied_zip.exists():
            shutil.copy2(archive, copied_zip)

        extracted_root = folder / "extracted"
        extraction_marker = extracted_root / ".extraction_complete"
        if not extraction_marker.is_file():
            if extracted_root.exists():
                shutil.rmtree(extracted_root)
            extracted_root.mkdir(parents=True)
            try:
                with zipfile.ZipFile(archive, "r") as zip_handle:
                    zip_handle.extractall(extracted_root)
            except zipfile.BadZipFile as exc:
                shutil.rmtree(extracted_root, ignore_errors=True)
                raise ValueError(f"Cannot unzip example archive {archive}: {exc}") from exc
            extraction_marker.touch()

        extracted_files = [
            path for path in extracted_root.rglob("*")
            if path.is_file()
        ]
        metadata = extract_metadata(extracted_files)

        ws.cell(row=row_number, column=column_numbers["DicomExamplePACSFolder"], value=pacs_folder)
        ws.cell(row=row_number, column=column_numbers["DicomExampleZIP"], value=str(copied_zip))
        ws.cell(row=row_number, column=column_numbers["ExtractedDICOMCount"], value=metadata["ExtractedDICOMCount"])
        for field in METADATA_FIELDS:
            ws.cell(row=row_number, column=column_numbers[field], value=metadata[field])

        result["samples"] += 1
        result["dicoms"] += int(metadata["ExtractedDICOMCount"])

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for column_name, width in {
        "A": 52,
        "B": 85,
        "C": 75,
        "D": 12,
        "DicomExamplePACSFolder": 50,
        "DicomExampleZIP": 90,
        "ExtractedDICOMCount": 20,
    }.items():
        column_letter = ws.cell(row=1, column=headers.index(column_name) + 1).column_letter if column_name in headers else None
        if column_letter is not None:
            ws.column_dimensions[column_letter].width = width
    for field in METADATA_FIELDS:
        ws.column_dimensions[
            ws.cell(row=1, column=headers.index(field) + 1).column_letter
        ].width = 55

    workbook.save(workbook_path)
    workbook.close()
    return result


def format_pydicom_value(value) -> str:
    if isinstance(value, MultiValue) or isinstance(value, (list, tuple)):
        return "\\".join(str(item) for item in value)
    return str(value).replace("\n", " ").strip()


def scan_session_archives_in_place(
    studies_root: Path,
    mapping_rows: list[dict[str, str]],
    session: str,
) -> dict[str, dict[str, object]]:
    archives_by_filename: dict[str, set[Path]] = defaultdict(set)

    for mapping in mapping_rows:
        if mapping["session"] != session:
            continue
        pacs_folder = studies_root / mapping["original_folder"]
        if not pacs_folder.is_dir():
            continue
        try:
            archives = pacs_folder.iterdir()
            for archive in archives:
                if archive.is_file() and archive.suffix.lower() == ".zip":
                    filename = normalize_archive_name(archive.name)
                    archives_by_filename[filename].add(archive)
        except OSError as exc:
            print(f"Warning: cannot read PACS folder {pacs_folder}: {exc}")

    result = {}
    for filename in sorted(archives_by_filename, key=natural_sort_key):
        metadata = {field: set() for field in METADATA_FIELDS}
        archives_scanned = 0
        readable_files = 0
        unreadable_files = 0

        for archive in sorted(archives_by_filename[filename], key=lambda path: natural_sort_key(str(path))):
            try:
                with zipfile.ZipFile(archive, "r") as zf:
                    archives_scanned += 1
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        try:
                            with zf.open(info) as member:
                                ds = dcmread(
                                    member,
                                    stop_before_pixels=True,
                                    specific_tags=METADATA_FIELDS,
                                    force=True,
                                )
                            if not hasattr(ds, "SeriesInstanceUID") and not hasattr(ds, "SeriesDescription"):
                                continue
                            readable_files += 1
                            for field in METADATA_FIELDS:
                                if hasattr(ds, field):
                                    value = format_pydicom_value(getattr(ds, field))
                                    if value:
                                        metadata[field].add(value)
                        except Exception:
                            unreadable_files += 1
            except (zipfile.BadZipFile, OSError) as exc:
                print(f"Warning: cannot scan archive {archive}: {exc}")

        result[filename] = {
            "values": metadata,
            "archives_scanned": archives_scanned,
            "readable_files": readable_files,
            "unreadable_files": unreadable_files,
        }

    return result


def enrich_session_in_place(
    workbook_path: Path,
    session_metadata: dict[str, dict[str, object]],
    session: str,
) -> None:
    workbook = load_workbook(workbook_path)
    if session not in workbook.sheetnames:
        workbook.close()
        return

    ws = workbook[session]
    headers = [cell.value for cell in ws[1]]
    added_headers = [
        "ArchivesScanned",
        "ReadableDICOMFiles",
        "UnreadableOrNonDICOMFiles",
    ]
    for field in METADATA_FIELDS:
        added_headers.extend([
            f"{field}UniqueCount",
            f"{field}UniqueValues",
        ])
    for header in added_headers:
        if header not in headers:
            headers.append(header)
            ws.cell(row=1, column=len(headers), value=header)
            ws.cell(row=1, column=len(headers)).font = Font(bold=True)
    column_numbers = {header: headers.index(header) + 1 for header in added_headers}

    for row_number in range(2, ws.max_row + 1):
        filename = ws.cell(row=row_number, column=1).value
        if not filename:
            continue
        scan = session_metadata.get(str(filename))
        if scan is None:
            ws.cell(row=row_number, column=column_numbers["ArchivesScanned"], value=0)
            ws.cell(row=row_number, column=column_numbers["ReadableDICOMFiles"], value=0)
            ws.cell(row=row_number, column=column_numbers["UnreadableOrNonDICOMFiles"], value=0)
            for field in METADATA_FIELDS:
                ws.cell(row=row_number, column=column_numbers[f"{field}UniqueCount"], value=0)
                ws.cell(row=row_number, column=column_numbers[f"{field}UniqueValues"], value="")
            continue

        ws.cell(row=row_number, column=column_numbers["ArchivesScanned"], value=scan["archives_scanned"])
        ws.cell(row=row_number, column=column_numbers["ReadableDICOMFiles"], value=scan["readable_files"])
        ws.cell(row=row_number, column=column_numbers["UnreadableOrNonDICOMFiles"], value=scan["unreadable_files"])
        for field in METADATA_FIELDS:
            values = sorted(scan["values"][field], key=natural_sort_key)
            ws.cell(row=row_number, column=column_numbers[f"{field}UniqueCount"], value=len(values))
            ws.cell(row=row_number, column=column_numbers[f"{field}UniqueValues"], value="; ".join(values))

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    workbook.save(workbook_path)
    workbook.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inventory Calgary PACS DICOM ZIP filenames by BIDS session."
    )
    parser.add_argument(
        "--mapping",
        type=Path,
        default=Path("/Volumes/BIDS/CL_PDP/code/PDP_BIDS_renaming_log_20260319.csv"),
        help="PDP BIDS renaming mapping CSV.",
    )
    parser.add_argument(
        "--studies-root",
        type=Path,
        default=Path("/Volumes/Studies/CL_ACH_PDC19P"),
        help="Root folder containing archived PACS folders.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/Volumes/BIDS/CL_PDP/code/BIDS_overhaul_work/calgary_raw_pacs_dicom_inventory.xlsx"),
        help="Output Excel workbook.",
    )
    parser.add_argument(
        "--sample-root",
        type=Path,
        default=Path("/Volumes/BIDS/CL_PDP/code/BIDS_overhaul_work/Sample_data"),
        help="Folder for extracted PACS sample archives, grouped by session.",
    )
    parser.add_argument(
        "--enrich-sessions",
        action="store_true",
        help="Copy and unzip one example per filename for every session and append DICOM metadata.",
    )
    parser.add_argument(
        "--enrich-in-place",
        action="store_true",
        help="Read every DICOM header inside matching ZIP archives without copying or extracting them.",
    )
    parser.add_argument(
        "--sessions",
        nargs="+",
        default=["ses-01y", "ses-02y", "ses-03m", "ses-03y", "ses-04y", "ses-05y", "ses-unsuccessful"],
        help="Session sheets to enrich.",
    )
    args = parser.parse_args()

    mapping_rows = read_mapping(args.mapping.resolve())
    inventory, missing_rows = build_inventory(
        args.studies_root.resolve(),
        mapping_rows,
    )
    output_path = args.output.resolve()
    write_workbook(output_path, inventory, missing_rows)
    if args.enrich_sessions:
        for session in args.sessions:
            sample_result = enrich_session_workbook(
                output_path,
                args.studies_root.resolve(),
                mapping_rows,
                args.sample_root.resolve(),
                session,
            )
            print(
                f"{session} samples: "
                f"{sample_result['samples']} archives, "
                f"{sample_result['dicoms']} readable DICOM instances, "
                f"{sample_result['missing']} filenames without examples"
            )
    if args.enrich_in_place:
        in_place_sessions = args.sessions
        if not in_place_sessions:
            in_place_sessions = [
                name for name in sorted(inventory, key=session_sort_key)
                if SESSION_RE.fullmatch(name)
            ]
        for session in in_place_sessions:
            print(f"Scanning {session} DICOM headers in place...")
            session_metadata = scan_session_archives_in_place(
                args.studies_root.resolve(),
                mapping_rows,
                session,
            )
            enrich_session_in_place(output_path, session_metadata, session)
            print(
                f"{session}: scanned {len(session_metadata)} normalized archive names"
            )
    validate_output(output_path)
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
