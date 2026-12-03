#!/usr/bin/env python3
"""Stage PDP PFiles and PROBE Screen Saves in BIDS sourcedata.

For each row of the mapping CSV:
  1. PFiles: find the folder in /Volumes/Pfiles whose name contains the row's
     ExamID and scan date (the date comes from "Original Folder Name") and copy
     it to sourcedata/PFiles/<sub>/<ses>/.
  2. Screen Saves (only when exactly one PFiles folder matched): in the DICOM
     dataset (Source Directory / Original Folder Name), find every "*PROBE*.zip".
     Each PROBE's paired Screen Save is the .zip whose leading sequence counter
     is the PROBE counter + 20000 (e.g. "5-PROBE..." pairs with "20005-...").
     Screen Saves are copied to a working folder on the Desktop, unzipped,
     converted with dcm2niix, and the NIfTI + JSON are copied to
     sourcedata/PFiles/<sub>/<ses>/.

DICOM datasets are only read, never modified. Existing destinations are never
overwritten. Use --dry-run to preview without copying, converting, or logging.
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import subprocess
import sys
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from os.path import lexists
from pathlib import Path

from volume_checks import report_unavailable_volumes

MAPPING_CSV = Path(
    "/Volumes/BIDS/CL_PDP_2026-reconvert/sourcedata/"
    "PDP_study-code_sub-ses_mapping_20261126.csv"
)
PFILES_ROOT = Path("/Volumes/Pfiles")
SOURCEDATA = Path("/Volumes/BIDS/CL_PDP_2026-reconvert/sourcedata/site-Calgary/PFiles")
WORK_ROOT = Path.home() / "Desktop" / "PDP_screen_saves"  # local scratch copies
LOG_CSV = Path("/Volumes/BIDS/CL_PDP_2026-reconvert/code/PDP_Pfiles_to_sourcedata_copy_log.csv")

REQUIRED_COLUMNS = {
    "ExamID", "Original Folder Name", "Source Directory",
    "Subject Folder", "Sorted Folder Name",
}
IGNORED_SESSIONS = {"dcm2bids-ignore", "ses-unsuccessful"}
SCREEN_SAVE_OFFSET = 20000        # Screen Save counter = PROBE counter + 20000
EXCLUDED_SCREEN_SAVES = {20002}   # unwanted localizer screen save
LOG_COLUMNS = (
    "timestamp_utc", "kind", "mapping_row", "exam_id", "subject", "session",
    "status", "source", "destination", "message",
)
# Statuses that make the script exit non-zero (everything else is informational).
FAILED = {
    "copy_failed", "conversion_failed", "dicom_source_not_found",
    "probe_not_found", "screen_save_not_found", "multiple_screen_saves",
}


@dataclass(frozen=True)
class Row:
    """One mapping CSV row (number = line number in the CSV file)."""
    number: int
    exam_id: str
    folder: str       # "Original Folder Name"
    source_dir: str   # "Source Directory"
    subject: str
    session: str

    @property
    def scan_date(self) -> str:
        """Scan date as YYYY-MM-DD from the single 8-digit date in the folder name."""
        dates = re.findall(r"(?<!\d)(\d{8})(?!\d)", self.folder)
        return f"{dates[0][:4]}-{dates[0][4:6]}-{dates[0][6:]}" if len(dates) == 1 else ""

    @property
    def dicom_dir(self) -> Path:
        return Path(self.source_dir) / self.folder

    @property
    def session_dir(self) -> Path:
        """Sourcedata destination for this subject/session."""
        return SOURCEDATA / self.subject / self.session

    def log(self, kind, status, source="", destination="", message="") -> dict:
        """Build one log entry (also used for terminal output and the exit code)."""
        return {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "kind": kind, "mapping_row": self.number, "exam_id": self.exam_id,
            "subject": self.subject, "session": self.session, "status": status,
            "source": source, "destination": destination, "message": message,
        }


def read_rows(path: Path) -> list[Row]:
    """Read the mapping CSV, skipping sessions that are marked as ignored."""
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Mapping CSV is missing columns: {', '.join(sorted(missing))}")
        field = lambda r, key: (r.get(key) or "").strip()  # noqa: E731
        rows = [
            Row(n, field(r, "ExamID"), field(r, "Original Folder Name"),
                field(r, "Source Directory"), field(r, "Subject Folder"),
                field(r, "Sorted Folder Name"))
            for n, r in enumerate(reader, start=2)  # line 1 is the header
        ]
    return [r for r in rows if r.session.casefold() not in IGNORED_SESSIONS]


def validate(row: Row) -> str:
    """Return a description of the first problem with the row, or '' if it is usable."""
    checks = (
        ("ExamID", row.exam_id, r"\d{5}"),
        ("subject", row.subject, r"sub-[A-Za-z0-9]+"),
        ("session", row.session, r"ses-[A-Za-z0-9]+"),
    )
    for label, value, pattern in checks:
        if not re.fullmatch(pattern, value):
            return f"Invalid {label}: {value!r}"
    return "" if row.scan_date else "Original Folder Name needs exactly one YYYYMMDD date"


def find_pfiles(row: Row, folders: list[Path]) -> list[Path]:
    """PFiles folders whose name contains EXAM<ExamID> and the scan date."""
    exam = re.compile(rf"(?i)(?<!\d)EXAM{row.exam_id}(?!\d)")
    date = re.compile(rf"(?<!\d){row.scan_date}(?!\d)")
    return [f for f in folders if exam.search(f.name) and date.search(f.name)]


def copy_pfiles(row: Row, source: Path, dry_run: bool) -> dict:
    """Copy one PFiles exam folder to sourcedata/<sub>/<ses>/<exam folder>."""
    destination = row.session_dir / source.name
    if lexists(destination):
        status = "destination_exists"
    elif dry_run:
        status = "would_copy"
    else:
        try:
            shutil.copytree(source, destination, copy_function=shutil.copy2)
            status = "copied"
        except OSError as error:
            shutil.rmtree(destination, ignore_errors=True)  # remove partial copy
            return row.log("pfiles", "copy_failed", source, destination, str(error))
    return row.log("pfiles", status, source, destination)


def convert_screen_save(row: Row, probe_counter: int, screen: Path,
                        run: int | None, dry_run: bool) -> dict:
    """Copy a Screen Save zip to the Desktop, unzip + convert it, copy NIfTI/JSON to sourcedata."""
    stem = f"{row.subject}_{row.session}_nuc-1H_voi-acc"
    stem += (f"_run-{run:02d}" if run else "") + "_screensave"
    nifti, sidecar = row.session_dir / f"{stem}.nii.gz", row.session_dir / f"{stem}.json"
    note = f"PROBE {probe_counter} -> {screen.name}"
    log = lambda status, message=note: row.log("screen_save", status, screen, nifti, message)  # noqa: E731

    if lexists(nifti) or lexists(sidecar):
        return log("destination_exists")
    if dry_run:
        return log("would_convert")

    work = WORK_ROOT / f"{row.subject}_{row.session}" / screen.stem
    try:
        shutil.rmtree(work, ignore_errors=True)  # always start from a clean working copy
        (work / "dicom").mkdir(parents=True)
        (work / "nifti").mkdir()
        local_zip = work / screen.name
        shutil.copy2(screen, local_zip)          # the DICOM dataset itself is only read
        with zipfile.ZipFile(local_zip) as archive:
            archive.extractall(work / "dicom")
        subprocess.run(
            ["dcm2niix", "-b", "y", "-ba", "y", "-z", "y", "-f", "screensave_%s",
             "-o", str(work / "nifti"), str(work / "dicom")],
            check=True, capture_output=True, text=True,
        )
        niftis = list((work / "nifti").glob("*.nii.gz"))
        jsons = list((work / "nifti").glob("*.json"))
        if len(niftis) != 1 or len(jsons) != 1:
            raise ValueError(f"Expected one NIfTI and one JSON, found {len(niftis)} and {len(jsons)}")

        row.session_dir.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(niftis[0], nifti)
            shutil.copy2(jsons[0], sidecar)
        except OSError:  # never leave half a NIfTI/JSON pair behind
            nifti.unlink(missing_ok=True)
            sidecar.unlink(missing_ok=True)
            raise
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        return log("conversion_failed", f"{note}; {getattr(error, 'stderr', None) or error}")
    return log("copied")


def stage_screen_saves(row: Row, dry_run: bool) -> list[dict]:
    """Pair each PROBE zip in the DICOM dataset with its Screen Save and convert the pairs."""
    dicom_dir = row.dicom_dir
    if not (dicom_dir.is_absolute() and dicom_dir.is_dir()):
        return [row.log("screen_save", "dicom_source_not_found", dicom_dir,
                        message="DICOM source folder unavailable")]

    # Index every zip by its leading sequence counter ("5-PROBE ...zip" -> 5).
    archives: dict[int, list[Path]] = {}
    for path in sorted(dicom_dir.rglob("*")):
        match = re.match(r"(\d+)-", path.name)
        if match and path.is_file() and path.suffix.casefold() == ".zip":
            archives.setdefault(int(match[1]), []).append(path)

    probes = {n: p for n, paths in archives.items() for p in paths
              if "probe" in p.name.casefold() and n < SCREEN_SAVE_OFFSET}
    if not probes:
        return [row.log("screen_save", "probe_not_found", dicom_dir,
                        message="No PROBE .zip archives found")]

    results, pairs = [], []
    for counter, probe in sorted(probes.items()):
        target = counter + SCREEN_SAVE_OFFSET
        found = archives.get(target, [])
        if target in EXCLUDED_SCREEN_SAVES:
            results.append(row.log("screen_save", "screen_save_excluded", probe,
                                   message=f"PROBE {counter}: Screen Save {target} is excluded"))
        elif len(found) != 1:
            status = "screen_save_not_found" if not found else "multiple_screen_saves"
            results.append(row.log("screen_save", status, probe,
                                   message=f"PROBE {counter} expects one Screen Save {target}; found {len(found)}"))
        else:
            pairs.append((counter, found[0]))

    for run, (counter, screen) in enumerate(pairs, start=1):
        # Only add a run-NN entity when the session has several PROBE/Screen Save pairs.
        results.append(convert_screen_save(row, counter, screen, run if len(pairs) > 1 else None, dry_run))
    return results


def process_row(row: Row, error: str, matches: list[Path], dry_run: bool) -> list[dict]:
    """Copy the row's PFiles, then stage its Screen Saves (needs one unique PFiles match)."""
    if error:
        return [row.log("pfiles", "invalid_mapping", message=error)]
    if len(matches) != 1:
        status = "pfiles_folder_not_found" if not matches else "multiple_pfiles_matches"
        return [row.log("pfiles", status, message="; ".join(map(str, matches)))]
    return [copy_pfiles(row, matches[0], dry_run), *stage_screen_saves(row, dry_run)]


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy mapped PFiles and their paired PROBE Screen Saves.")
    parser.add_argument("--dry-run", action="store_true",
                        help="show planned work without copying, converting, or logging")
    dry_run = parser.parse_args().dry_run

    if report_unavailable_volumes((Path("/Volumes/BIDS"), PFILES_ROOT)):
        return 1
    try:
        if not dry_run and not shutil.which("dcm2niix"):
            raise RuntimeError("dcm2niix is not available on PATH.")

        # Plan: validate each row and look for its PFiles folder once, up front.
        folders = sorted(p for p in PFILES_ROOT.iterdir() if p.is_dir())
        plan = []
        for row in read_rows(MAPPING_CSV):
            error = validate(row)
            plan.append((row, error, [] if error else find_pfiles(row, folders)))

        # Make sure every /Volumes/<name> holding a DICOM source we will read is mounted.
        volumes = {Path(*r.dicom_dir.parts[:3]) for r, _, m in plan
                   if len(m) == 1 and r.dicom_dir.parts[:2] == ("/", "Volumes") and len(r.dicom_dir.parts) > 2}
        if volumes and report_unavailable_volumes(sorted(volumes)):
            return 1

        results = []
        for row, error, matches in plan:
            for entry in process_row(row, error, matches, dry_run):
                results.append(entry)
                if entry["status"] != "pfiles_folder_not_found":  # too noisy for the terminal
                    print(f"{entry['subject']}/{entry['session']} | {entry['kind']} "
                          f"{entry['status']} | {entry['source'] or entry['message']}")

        counts = Counter((e["kind"], e["status"]) for e in results
                         if e["status"] != "pfiles_folder_not_found")
        print("\nSummary:")
        for (kind, status), count in sorted(counts.items()):
            print(f"  {kind} {status}: {count}")

        if dry_run:
            print("Dry run: nothing copied, converted, or logged.")
        else:
            is_new = not LOG_CSV.exists() or LOG_CSV.stat().st_size == 0
            with LOG_CSV.open("a", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=LOG_COLUMNS)
                if is_new:
                    writer.writeheader()
                writer.writerows(results)
            print(f"Log appended: {LOG_CSV}")

        return int(any(e["status"] in FAILED for e in results))
    except (OSError, ValueError, RuntimeError, csv.Error) as error:
        print(f"PFiles copy stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
