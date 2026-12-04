#!/usr/bin/env python3
"""Copy one Calgary PACS ZIP example per inventory filename and session."""

import argparse
import csv
import re
import shutil
from pathlib import Path

from openpyxl import load_workbook


SESSIONS = (
    "ses-03m",
    "ses-01y",
    "ses-02y",
    "ses-03y",
    "ses-04y",
    "ses-05y",
)
SEQUENCE_PREFIX_RE = re.compile(r"^\d+-")


def natural_sort_key(value: str) -> tuple:
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in re.split(r"(\d+)", value)
    )


def normalize_zip_name(name: str) -> str:
    stem = name[:-4] if name.lower().endswith(".zip") else name
    return SEQUENCE_PREFIX_RE.sub("", stem, count=1)


def header_indices(worksheet) -> dict[str, int]:
    return {
        str(cell.value).strip().lower(): cell.column - 1
        for cell in worksheet[1]
        if cell.value is not None
    }


def index_zip_archives(source_folder: Path) -> dict[str, list[Path]]:
    archives: dict[str, list[Path]] = {}
    if not source_folder.is_dir():
        return archives
    try:
        for path in source_folder.iterdir():
            if path.is_file() and path.suffix.lower() == ".zip":
                archives.setdefault(normalize_zip_name(path.name), []).append(path)
    except OSError as exc:
        print(f"Warning: cannot list source folder {source_folder}: {exc}")
        return {}
    for matches in archives.values():
        matches.sort(key=lambda path: natural_sort_key(path.name))
    return archives


def find_source_archive(
    filename: str,
    source_names: list[str],
    studies_root: Path,
    folder_cache: dict[Path, dict[str, list[Path]]],
) -> Path | None:
    for source_name in source_names:
        folder = studies_root / source_name
        if folder not in folder_cache:
            folder_cache[folder] = index_zip_archives(folder)
        matches = folder_cache[folder].get(filename, [])
        if matches:
            return matches[0]
    return None


def copy_archive(source: Path, destination: Path) -> str:
    if destination.exists():
        raise FileExistsError(
            f"Destination already exists; refusing to overwrite: {destination}"
        )
    partial = destination.with_name(destination.name + ".partial")
    try:
        shutil.copyfile(source, partial)
        if partial.stat().st_size != source.stat().st_size:
            raise OSError(f"Copied file size does not match source: {source}")
        partial.replace(destination)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    return destination.name


def generate(
    workbook_path: Path,
    studies_root: Path,
    output_root: Path,
    dry_run: bool = False,
) -> None:
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    folder_cache: dict[Path, dict[str, list[Path]]] = {}
    grand_total = 0
    grand_missing = 0
    grand_bytes = 0

    try:
        for session in SESSIONS:
            if session not in workbook.sheetnames:
                raise ValueError(f"Inventory workbook has no {session} sheet")
            worksheet = workbook[session]
            columns = header_indices(worksheet)
            filename_index = columns.get("filename")
            source_index = columns.get("example pacs source folders")
            if filename_index is None or source_index is None:
                raise ValueError(
                    f"{session} requires 'filename' and "
                    "'example PACS source folders' columns"
                )

            session_root = output_root / session
            rows = []
            copied = 0
            missing = 0
            byte_count = 0

            for values in worksheet.iter_rows(min_row=2, values_only=True):
                filename_value = values[filename_index]
                if not filename_value:
                    continue
                filename = str(filename_value).strip()
                source_value = values[source_index]
                source_names = [
                    item.strip()
                    for item in str(source_value or "").split(",")
                    if item.strip()
                ]
                source = find_source_archive(
                    filename,
                    source_names,
                    studies_root,
                    folder_cache,
                )

                if source is None:
                    rows.append({
                        "session": session,
                        "inventory filename": filename,
                        "copied ZIP filename": "",
                        "PACS source folder": "",
                        "source archive path": "",
                        "destination archive path": "",
                        "status": "MISSING",
                    })
                    missing += 1
                    continue

                destination = session_root / source.name
                if not dry_run:
                    session_root.mkdir(parents=True, exist_ok=True)
                    copied_name = copy_archive(source, destination)
                else:
                    copied_name = source.name

                rows.append({
                    "session": session,
                    "inventory filename": filename,
                    "copied ZIP filename": copied_name,
                    "PACS source folder": source.parent.name,
                    "source archive path": str(source),
                    "destination archive path": str(destination),
                    "status": "DRY RUN" if dry_run else "COPIED",
                })
                copied += 1
                byte_count += source.stat().st_size

            if not dry_run:
                session_root.mkdir(parents=True, exist_ok=True)
                csv_path = session_root / "source_inventory.csv"
                fieldnames = [
                    "session",
                    "inventory filename",
                    "copied ZIP filename",
                    "PACS source folder",
                    "source archive path",
                    "destination archive path",
                    "status",
                ]
                with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
                    writer = csv.DictWriter(handle, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(rows)

            print(
                f"{session}: {copied} copied, {missing} missing, "
                f"{byte_count / 1_000_000_000:.2f} GB"
            )
            grand_total += copied
            grand_missing += missing
            grand_bytes += byte_count
    finally:
        workbook.close()

    mode = "Would copy" if dry_run else "Copied"
    print(
        f"{mode} {grand_total} archives, {grand_missing} missing, "
        f"{grand_bytes / 1_000_000_000:.2f} GB total"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workbook",
        type=Path,
        default=Path(
            "/Volumes/BIDS/CL_PDP/code/BIDS_overhaul_work/"
            "calgary_raw_pacs_dicom_inventory.xlsx"
        ),
    )
    parser.add_argument(
        "--studies-root",
        type=Path,
        default=Path("/Volumes/Studies/CL_ACH_PDC19P"),
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path(
            "/Volumes/BIDS/CL_PDP/code/BIDS_overhaul_work/synthetic_subjects"
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List planned copies without writing files.",
    )
    args = parser.parse_args()
    generate(
        args.workbook.resolve(),
        args.studies_root.resolve(),
        args.output_root.resolve(),
        args.dry_run,
    )


if __name__ == "__main__":
    main()
