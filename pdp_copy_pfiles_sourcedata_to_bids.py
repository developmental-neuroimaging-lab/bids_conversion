#!/usr/bin/env python3
"""Copy staged PDP Pfiles and Screen Saves into each BIDS session mrs directory.

The script reads subject/session labels from the mapping CSV, then finds all
`.7` files staged below:

    sourcedata/site-Calgary/PFiles/<subject>/<session>/

Each Pfile is copied to:

    site-Calgary/<subject>/<session>/mrs/

Files omit the `run` entity when there is only one Pfile:

    sub-14039a_ses-05y_nuc-1H_voi-acc_svs.7

When a session has multiple Pfiles, they receive sequential run labels:

    sub-14039a_ses-05y_nuc-1H_voi-acc_run-01_svs.7

When a session has multiple Pfiles, they receive sequential run numbers in
Series-number and then filename order. Screen Save `.nii.gz` files and
matching `.json` sidecars are copied with their existing names. Source files
and sidecars in sourcedata are left unchanged. The script does not convert
Pfiles to NIfTI-MRS, so the resulting `.7` files are not BIDS-valid MRS data.

Rows marked `dcm2bids-ignore` or the legacy `ses-unsuccessful` label are
skipped. A destination file with the same name is never overwritten. Results
from real runs are appended to a CSV log beside the mapping CSV.

Examples:
    python3 pdp_copy_pfiles_sourcedata_to_bids.py --dry-run
    python3 pdp_copy_pfiles_sourcedata_to_bids.py
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from volume_checks import report_unavailable_volumes


MAPPING_CSV = Path(
    "/Volumes/BIDS/CL_PDP_2026-reconvert/sourcedata/"
    "PDP_study-code_sub-ses_mapping_20261126.csv"
)
SOURCEDATA_ROOT = Path(
    "/Volumes/BIDS/CL_PDP_2026-reconvert/sourcedata/site-Calgary/PFiles"
)
BIDS_ROOT = Path("/Volumes/BIDS/CL_PDP_2026-reconvert/site-Calgary")
LOG_FILE = Path("/Volumes/BIDS/CL_PDP_2026-reconvert/code/PDP_Pfiles_to_BIDS_log.csv")

IGNORED_SESSION_LABELS = {"dcm2bids-ignore", "ses-unsuccessful"}
REQUIRED_COLUMNS = {"Subject Folder", "Sorted Folder Name"}
SUBJECT_PATTERN = re.compile(r"sub-[A-Za-z0-9]+\Z")
SESSION_PATTERN = re.compile(r"ses-[A-Za-z0-9]+\Z")
SERIES_PATTERN = re.compile(r"(?i)series(\d+)")
LOG_COLUMNS = (
    "timestamp_utc",
    "mapping_rows",
    "subject",
    "session",
    "source_pfile",
    "destination_pfile",
    "status",
    "message",
)


@dataclass(frozen=True)
class SessionJob:
    """One unique BIDS subject/session, including its mapping row numbers."""

    subject: str
    session: str
    mapping_rows: tuple[int, ...]


@dataclass(frozen=True)
class CopyResult:
    """Result for one Pfile or one session with no Pfiles."""

    job: SessionJob
    status: str
    source_pfile: Path | None = None
    destination_pfile: Path | None = None
    message: str = ""


def parse_arguments() -> argparse.Namespace:
    """Parse command-line options."""
    parser = argparse.ArgumentParser(
        description=(
            "Copy staged PDP Pfiles and Screen Saves into final session mrs folders."
        ),
        epilog=(
            "Examples:\n"
            "  python3 pdp_copy_pfiles_sourcedata_to_bids.py --dry-run\n"
            "  python3 pdp_copy_pfiles_sourcedata_to_bids.py"
        ),
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="list planned copies without copying files or writing the log",
    )
    return parser.parse_args()


def read_session_jobs(mapping_csv: Path) -> tuple[list[SessionJob], int]:
    """Read unique valid subject/session targets by mapping CSV header."""
    grouped_rows: dict[tuple[str, str], list[int]] = defaultdict(list)
    ignored_rows = 0

    with mapping_csv.open("r", newline="", encoding="utf-8-sig") as mapping_file:
        reader = csv.DictReader(mapping_file)
        missing_columns = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(f"Mapping CSV is missing required columns: {missing}")

        for row_number, row in enumerate(reader, start=2):
            session = (row.get("Sorted Folder Name") or "").strip()
            if session.casefold() in IGNORED_SESSION_LABELS:
                ignored_rows += 1
                continue

            subject = (row.get("Subject Folder") or "").strip()
            if not SUBJECT_PATTERN.fullmatch(subject):
                raise ValueError(
                    f"Invalid Subject Folder on mapping row {row_number}: {subject!r}"
                )
            if not SESSION_PATTERN.fullmatch(session):
                raise ValueError(
                    f"Invalid Sorted Folder Name on mapping row {row_number}: "
                    f"{session!r}"
                )

            grouped_rows[(subject, session)].append(row_number)

    jobs = [
        SessionJob(subject, session, tuple(row_numbers))
        for (subject, session), row_numbers in sorted(grouped_rows.items())
    ]
    return jobs, ignored_rows


def natural_sort_key(value: str) -> tuple[tuple[int, int | str], ...]:
    """Sort path components so numbered Series names use numeric order."""
    parts = re.split(r"(\d+)", value.casefold())
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in parts
        if part
    )


def find_pfiles(session_source: Path) -> list[Path]:
    """Find staged Pfiles and order them by Series number and relative path."""
    pfiles = [
        path
        for path in session_source.rglob("*")
        if path.is_file() and path.suffix.casefold() == ".7"
    ]

    def sort_key(path: Path) -> tuple[int, tuple[tuple[int, int | str], ...]]:
        relative_path = path.relative_to(session_source).as_posix()
        series_numbers = [
            int(match.group(1))
            for match in SERIES_PATTERN.finditer(relative_path)
        ]
        series_number = series_numbers[0] if series_numbers else -1
        return series_number, natural_sort_key(relative_path)

    return sorted(pfiles, key=sort_key)


def find_screen_saves(session_source: Path) -> tuple[list[Path], list[Path]]:
    """Find staged Screen Save NIfTIs and JSON sidecars."""
    niftis = []
    sidecars = []
    for path in session_source.rglob("*"):
        name = path.name.casefold()
        if name.endswith("_screensave.nii.gz"):
            niftis.append(path)
        elif name.endswith("_screensave.json"):
            sidecars.append(path)
    return sorted(niftis), sorted(sidecars)


def destination_name(job: SessionJob, run_number: int | None = None) -> str:
    """Create the agreed local filename for an MRS Pfile."""
    name = f"{job.subject}_{job.session}_nuc-1H_voi-acc"
    if run_number is not None:
        name += f"_run-{run_number:02d}"
    return f"{name}_svs.7"


def copy_without_overwriting(source: Path, destination: Path) -> None:
    """Copy one Pfile using exclusive creation so existing files are preserved."""
    created_destination = False
    try:
        with source.open("rb") as source_file:
            with destination.open("xb") as destination_file:
                created_destination = True
                shutil.copyfileobj(source_file, destination_file, length=1024 * 1024)
                destination_file.flush()
        shutil.copystat(source, destination)
    except BaseException:
        if created_destination:
            destination.unlink(missing_ok=True)
        raise


def copy_screen_save_pair(
    job: SessionJob,
    source_nifti: Path,
    source_sidecar: Path,
    destination_directory: Path,
    dry_run: bool,
) -> CopyResult:
    destination_nifti = destination_directory / source_nifti.name
    destination_sidecar = destination_directory / source_sidecar.name
    source = source_nifti

    if source_nifti.is_symlink() or source_sidecar.is_symlink():
        return CopyResult(
            job,
            "screen_save_source_symlink_skipped",
            source,
            destination_nifti,
            "Refusing to copy a symlinked Screen Save file.",
        )
    if not source_nifti.is_file() or not source_sidecar.is_file():
        missing = []
        if not source_nifti.is_file():
            missing.append(f"NIfTI: {source_nifti}")
        if not source_sidecar.is_file():
            missing.append(f"JSON: {source_sidecar}")
        return CopyResult(
            job,
            "screen_save_pair_incomplete",
            source,
            destination_nifti,
            "Missing staged Screen Save file(s): " + "; ".join(missing),
        )

    destination_directories = (
        BIDS_ROOT / job.subject,
        BIDS_ROOT / job.subject / job.session,
        destination_directory,
    )
    if any(path.is_symlink() for path in destination_directories):
        return CopyResult(
            job,
            "screen_save_destination_symlink_skipped",
            source,
            destination_nifti,
            "Refusing to write through a symlinked destination directory.",
        )
    if any(
        path.exists() or path.is_symlink()
        for path in (destination_nifti, destination_sidecar)
    ):
        return CopyResult(
            job,
            "screen_save_destination_exists",
            source,
            destination_nifti,
            "Existing NIfTI or JSON destination was left unchanged.",
        )
    if dry_run:
        return CopyResult(
            job,
            "screen_save_would_copy",
            source,
            destination_nifti,
            f"Dry run; NIfTI and JSON would be copied. JSON: {destination_sidecar}",
        )

    copied_nifti = False
    try:
        destination_directory.mkdir(parents=True, exist_ok=True)
        copy_without_overwriting(source_nifti, destination_nifti)
        copied_nifti = True
        copy_without_overwriting(source_sidecar, destination_sidecar)
    except FileExistsError:
        if copied_nifti:
            destination_nifti.unlink(missing_ok=True)
        return CopyResult(
            job,
            "screen_save_destination_exists",
            source,
            destination_nifti,
            "Destination appeared during copy; existing files were left unchanged.",
        )
    except OSError as error:
        if copied_nifti:
            destination_nifti.unlink(missing_ok=True)
        return CopyResult(
            job,
            "screen_save_copy_failed",
            source,
            destination_nifti,
            str(error),
        )
    except BaseException:
        if copied_nifti:
            destination_nifti.unlink(missing_ok=True)
        raise
    return CopyResult(
        job,
        "screen_save_copied",
        source,
        destination_nifti,
        (
            "Screen Save NIfTI and JSON copied. "
            f"Source JSON: {source_sidecar}; destination JSON: {destination_sidecar}"
        ),
    )


def copy_session_screen_saves(
    job: SessionJob, session_source: Path, destination: Path, dry_run: bool
) -> list[CopyResult]:
    """Copy staged Screen Save NIfTI/JSON pairs without changing their names."""
    niftis, sidecars = find_screen_saves(session_source)
    sidecars_by_stem = {
        str(path.with_suffix("")).casefold(): path for path in sidecars
    }
    nifti_stems = set()
    results = []

    for nifti in niftis:
        stem = str(nifti.with_name(nifti.name[:-7])).casefold()
        nifti_stems.add(stem)
        sidecar = sidecars_by_stem.get(stem)
        if sidecar is None:
            sidecar = nifti.with_name(nifti.name[:-7] + ".json")
        results.append(
            copy_screen_save_pair(job, nifti, sidecar, destination, dry_run)
        )

    for sidecar in sidecars:
        if str(sidecar.with_suffix("")).casefold() not in nifti_stems:
            nifti = sidecar.with_name(sidecar.name[:-5] + ".nii.gz")
            results.append(
                CopyResult(
                    job,
                    "screen_save_pair_incomplete",
                    nifti,
                    destination / nifti.name,
                    f"Missing staged Screen Save NIfTI: {nifti}",
                )
            )
    return results


def copy_session_pfiles(
    job: SessionJob, dry_run: bool
) -> list[CopyResult]:
    """Copy staged Pfiles and Screen Saves to the session's MRS directory."""
    session_source = SOURCEDATA_ROOT / job.subject / job.session
    session_destination = BIDS_ROOT / job.subject / job.session / "mrs"

    if not session_source.is_dir():
        return [
            CopyResult(
                job,
                "sourcedata_session_not_found",
                message=f"Staged Pfiles session directory not found: {session_source}",
            )
        ]

    pfiles = find_pfiles(session_source)
    results: list[CopyResult] = []
    if not pfiles:
        results.append(
            CopyResult(
                job,
                "no_pfiles_found",
                message=f"No .7 files found below {session_source}.",
            )
        )
    else:
        destination_subject = BIDS_ROOT / job.subject
        destination_session = destination_subject / job.session
        for run_number, source_pfile in enumerate(pfiles, start=1):
            name_run = run_number if len(pfiles) > 1 else None
            destination_pfile = session_destination / destination_name(job, name_run)
            if any(
                path.is_symlink()
                for path in (
                    destination_subject,
                    destination_session,
                    session_destination,
                )
            ):
                results.append(
                    CopyResult(
                        job,
                        "destination_symlink_skipped",
                        source_pfile,
                        destination_pfile,
                        "Refusing to write through a symlinked destination directory.",
                    )
                )
                continue
            if source_pfile.is_symlink():
                results.append(
                    CopyResult(
                        job,
                        "source_symlink_skipped",
                        source_pfile,
                        destination_pfile,
                        "Refusing to copy a symlinked Pfile.",
                    )
                )
                continue
            if destination_pfile.exists() or destination_pfile.is_symlink():
                results.append(
                    CopyResult(
                        job,
                        "destination_exists",
                        source_pfile,
                        destination_pfile,
                        "Existing destination was left unchanged.",
                    )
                )
                continue
            if dry_run:
                results.append(
                    CopyResult(
                        job,
                        "would_copy",
                        source_pfile,
                        destination_pfile,
                        "Dry run; no file copied.",
                    )
                )
                continue

            try:
                session_destination.mkdir(parents=True, exist_ok=True)
                copy_without_overwriting(source_pfile, destination_pfile)
            except FileExistsError:
                results.append(
                    CopyResult(
                        job,
                        "destination_exists",
                        source_pfile,
                        destination_pfile,
                        "Destination appeared during copy and was left unchanged.",
                    )
                )
            except OSError as error:
                results.append(
                    CopyResult(
                        job,
                        "copy_failed",
                        source_pfile,
                        destination_pfile,
                        str(error),
                    )
                )
            else:
                results.append(
                    CopyResult(
                        job,
                        "copied",
                        source_pfile,
                        destination_pfile,
                        "Pfile copied; sourcedata was left unchanged.",
                    )
                )

    results.extend(
        copy_session_screen_saves(
            job, session_source, session_destination, dry_run
        )
    )
    return results


def append_log(results: list[CopyResult]) -> None:
    """Append copy outcomes to the persistent CSV log."""
    log_exists = LOG_FILE.exists() and LOG_FILE.stat().st_size > 0
    needs_separator = False
    if log_exists:
        with LOG_FILE.open("rb") as log_file:
            log_file.seek(-1, 2)
            needs_separator = log_file.read(1) not in {b"\n", b"\r"}

    with LOG_FILE.open("a", newline="", encoding="utf-8") as log_file:
        if needs_separator:
            log_file.write("\n")
        writer = csv.DictWriter(log_file, fieldnames=LOG_COLUMNS)
        if not log_exists:
            writer.writeheader()
        timestamp = datetime.now(timezone.utc).isoformat()
        for result in results:
            writer.writerow(
                {
                    "timestamp_utc": timestamp,
                    "mapping_rows": ";".join(
                        str(row_number) for row_number in result.job.mapping_rows
                    ),
                    "subject": result.job.subject,
                    "session": result.job.session,
                    "source_pfile": (
                        str(result.source_pfile) if result.source_pfile else ""
                    ),
                    "destination_pfile": (
                        str(result.destination_pfile)
                        if result.destination_pfile
                        else ""
                    ),
                    "status": result.status,
                    "message": result.message,
                }
            )


def main() -> int:
    """Check the BIDS mount, copy mapped MRS files, and record results."""
    arguments = parse_arguments()
    if report_unavailable_volumes((Path("/Volumes/BIDS"),)):
        return 1

    try:
        if not MAPPING_CSV.is_file():
            raise FileNotFoundError(f"Mapping CSV not found: {MAPPING_CSV}")
        if not SOURCEDATA_ROOT.is_dir():
            raise FileNotFoundError(
                f"Staged Pfiles directory not found: {SOURCEDATA_ROOT}. "
                "Run Script 2 first."
            )
        if not BIDS_ROOT.is_dir():
            raise FileNotFoundError(f"Final BIDS dataset not found: {BIDS_ROOT}")

        jobs, ignored_rows = read_session_jobs(MAPPING_CSV)
        results: list[CopyResult] = []
        for job in jobs:
            session_results = copy_session_pfiles(job, arguments.dry_run)
            results.extend(session_results)
            for result in session_results:
                if result.status == "sourcedata_session_not_found":
                    continue
                print(
                    f"{job.subject}/{job.session} | {result.status} | "
                    f"{result.source_pfile or result.message} -> "
                    f"{result.destination_pfile or ''}"
                )

        counts: dict[str, int] = {}
        for result in results:
            if result.status == "sourcedata_session_not_found":
                continue
            counts[result.status] = counts.get(result.status, 0) + 1

        print("\nMRS transfer summary:")
        for status, count in sorted(counts.items()):
            print(f"  {status}: {count}")
        print(f"  ignored mapping rows: {ignored_rows}")

        if arguments.dry_run:
            print("\nDry run: no files copied and no log entries written.")
        else:
            append_log(results)
            print(f"\nTransfer log appended to: {LOG_FILE}")

        if any(
            result.status
            in {"copy_failed", "screen_save_copy_failed", "screen_save_pair_incomplete"}
            for result in results
        ):
            return 1
    except (OSError, ValueError, csv.Error) as error:
        print(f"Pfile transfer stopped: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
