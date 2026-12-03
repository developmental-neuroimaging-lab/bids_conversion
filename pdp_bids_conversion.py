#!/usr/bin/env python3
"""Reconvert mapped PDP sessions with local DICOM staging.

The script reads the PDP study-code mapping CSV, copies each eligible source
folder from the read-only Studies volume into a temporary directory on the
local computer, extracts ZIP archives there, and runs dcm2bids against the
local files. It then merges the generated subject/session folder into the
Calgary output dataset. The temporary source copy and local conversion output
are removed before the next session is processed.

By default, mappings are read from:
    /Volumes/BIDS/CL_PDP_2026-reconvert/sourcedata/
    PDP_study-code_sub-ses_mapping_20261126.csv

Each row's Source Directory and Original Folder Name identify its source:
    <Source Directory>/<Original Folder Name>

The command-line options are:
    --dry-run       Check the mapping and source folders without converting.
    --limit N       Process at most N eligible sessions (useful for a pilot).

Make sure the local workspace has enough free space for one session's
uncompressed DICOMs and temporary converted output.

Examples:
    python3 bids_pdp-reconvert_2026.py --dry-run
    python3 bids_pdp-reconvert_2026.py --limit 1
    python3 bids_pdp-reconvert_2026.py

Rows mapped to dcm2bids-ignore are skipped; the former ses-unsuccessful label
is also accepted for compatibility. Rows with notes are processed as mapped,
but their notes are printed for review. Existing destination files
with matching names and sizes are skipped regardless of modification time.
Different-size files are copied over; older files not produced by the new
conversion are left in place. On reruns, a mapping is skipped when the log
contains a prior successful conversion for its subject/session and NIfTI output
still exists. Duplicate mapping rows skipped for this reason are noted in the
log. New conversion attempts and skipped rows are appended to the existing CSV
log beside this script; previous log rows are not rewritten.

The mapping CSV must include the columns Source Directory, Original Folder
Name, Site, Subject Folder, Sorted Folder Name, and Notes. Source Directory is
an absolute directory path; the DICOM folder is its child named by Original
Folder Name.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path


MAPPING_CSV = Path(
    "/Volumes/BIDS/CL_PDP_2026-reconvert/sourcedata/"
    "PDP_study-code_sub-ses_mapping_20261126.csv"
)
LOCAL_WORKSPACE = Path("/Users/bryce/Desktop/Projects/BIDS_workspace")
DCM2BIDS_CONFIG = Path(
    "/Volumes/BIDS/CL_PDP_2026-reconvert/code/20261120_pdp_YYC_3m5y.json"
)
DESTINATION = Path("/Volumes/BIDS/CL_PDP_2026-reconvert/site-Calgary")
LOG_FILE = Path("/Volumes/BIDS/CL_PDP_2026-reconvert/code/bids_pdp-reconvert_2026_log.csv")

REQUIRED_COLUMNS = {
    "Source Directory",
    "Original Folder Name",
    "Site",
    "Subject Folder",
    "Sorted Folder Name",
    "Notes",
}
SUBJECT_PATTERN = re.compile(r"sub-[A-Za-z0-9]+\Z")
SESSION_PATTERN = re.compile(r"ses-[A-Za-z0-9]+\Z")
IGNORED_SESSION_LABELS = {"dcm2bids-ignore", "ses-unsuccessful"}

RAW_MODALITY_LABELS = {
    "T1": ("bravo", "t1", "mpnrage"),
    "T2": ("t2",),
    "T2star": ("t2*", "t2star", "swan"),
    "DWI": ("dti", "dwi"),
    "FMRI": ("fmri", "se_3mm_mb3"),
    "IHMT": ("ihmt",),
    "QSM": ("qsm",),
    "ASL": ("asl",),
    "MCDESPOT": ("mcdespot",),
}

LOG_COLUMNS = (
    "timestamp_utc",
    "original_folder",
    "subject",
    "session",
    "status",
    "raw_modalities",
    "destination_modalities",
    "raw_modalities_missing_from_destination",
    "files_copied",
    "files_skipped_same_size",
    "error",
)


@dataclass(frozen=True)
class ConversionJob:
    """One source folder and its mapped BIDS subject/session."""

    source_directory: Path
    original_folder: str
    site: str
    subject: str
    session: str
    notes: str


@dataclass(frozen=True)
class ConversionResult:
    """Outcome and modality inventory for one conversion attempt."""

    status: str
    raw_modalities: tuple[str, ...]
    destination_modalities: tuple[str, ...]
    files_copied: int
    files_skipped_same_size: int
    error: str = ""


def parse_arguments() -> argparse.Namespace:
    """Parse supported command-line options."""
    parser = argparse.ArgumentParser(
        description=(
            "Stage PDP DICOM data locally, convert one mapped session at a "
            "time with dcm2bids, and merge its BIDS files into site-Calgary."
        ),
        epilog=(
            "Examples:\n"
            "  python3 bids_pdp-reconvert_2026.py --dry-run\n"
            "  python3 bids_pdp-reconvert_2026.py --limit 1\n"
            "  python3 bids_pdp-reconvert_2026.py"
        ),
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="check mappings and report which rows would be skipped or processed",
    )
    parser.add_argument(
        "--limit",
        type=int,
        metavar="N",
        help="process at most N eligible sessions, in CSV order",
    )
    arguments = parser.parse_args()
    if arguments.limit is not None and arguments.limit < 1:
        parser.error("--limit must be a positive integer")
    return arguments


def read_jobs(mapping_csv: Path, destination: Path) -> tuple[list[ConversionJob], int]:
    """Read and validate the mapping CSV, returning jobs and skipped rows."""
    jobs: list[ConversionJob] = []
    skipped_sessions = 0

    with mapping_csv.open("r", newline="", encoding="utf-8-sig") as mapping_file:
        reader = csv.DictReader(mapping_file)
        fieldnames = set(reader.fieldnames or [])
        missing_columns = REQUIRED_COLUMNS - fieldnames
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(f"Mapping CSV is missing required columns: {missing}")

        for line_number, row in enumerate(reader, start=2):
            source_directory_text = (row.get("Source Directory") or "").strip()
            source_directory = Path(source_directory_text)
            original_folder = (row.get("Original Folder Name") or "").strip()
            site = (row.get("Site") or "").strip()
            subject = (row.get("Subject Folder") or "").strip()
            session = (row.get("Sorted Folder Name") or "").strip()
            notes = (row.get("Notes") or "").strip()

            if session.casefold() in IGNORED_SESSION_LABELS:
                skipped_sessions += 1
                print(
                    f"Skipping CSV row {line_number}: "
                    f"{original_folder} is marked {session}."
                )
                continue

            if not source_directory_text or not source_directory.is_absolute():
                raise ValueError(
                    f"Source Directory on CSV row {line_number} must be an "
                    f"absolute path: {source_directory_text!r}"
                )
            if (
                not original_folder
                or original_folder in {".", ".."}
                or Path(original_folder).name != original_folder
                or "/" in original_folder
                or "\\" in original_folder
            ):
                raise ValueError(
                    f"Invalid Original Folder Name on CSV row {line_number}: "
                    f"{original_folder!r}"
                )
            if site != destination.name:
                raise ValueError(
                    f"CSV row {line_number} is for {site!r}, but the destination "
                    f"folder is {destination.name!r}."
                )
            if not SUBJECT_PATTERN.fullmatch(subject):
                raise ValueError(
                    f"Invalid BIDS subject on CSV row {line_number}: {subject!r}"
                )
            if not SESSION_PATTERN.fullmatch(session):
                raise ValueError(
                    f"Invalid BIDS session on CSV row {line_number}: {session!r}"
                )

            jobs.append(
                ConversionJob(
                    source_directory=source_directory,
                    original_folder=original_folder,
                    site=site,
                    subject=subject,
                    session=session,
                    notes=notes,
                )
            )

    return jobs, skipped_sessions


def validate_fixed_paths() -> None:
    """Check that the configured inputs and output locations are available."""
    required_directories = {
        "local workspace": LOCAL_WORKSPACE,
        "BIDS destination": DESTINATION,
    }
    for label, path in required_directories.items():
        if not path.is_dir():
            raise FileNotFoundError(f"The {label} directory is not available: {path}")

    if not MAPPING_CSV.is_file():
        raise FileNotFoundError(f"Mapping CSV not found: {MAPPING_CSV}")
    if not DCM2BIDS_CONFIG.is_file():
        raise FileNotFoundError(f"dcm2bids config not found: {DCM2BIDS_CONFIG}")


def find_zip_archives(folder: Path) -> list[Path]:
    """Return ZIP archives below folder in deterministic order."""
    return sorted(
        path
        for path in folder.rglob("*")
        if path.is_file() and path.suffix.lower() == ".zip"
    )


def extract_zip_safely(archive_path: Path, destination: Path) -> None:
    """Extract a ZIP only when all its paths remain inside destination."""
    destination.mkdir(parents=True, exist_ok=True)
    extraction_root = destination.resolve()

    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            member_path = (destination / member.filename).resolve()
            if member_path != extraction_root and extraction_root not in member_path.parents:
                raise ValueError(
                    f"Unsafe path in ZIP archive {archive_path}: {member.filename!r}"
                )
        archive.extractall(destination)


def extract_all_archives(staged_source: Path) -> int:
    """Extract ZIP archives in the staged source, including nested ZIPs."""
    archive_count = 0
    extraction_root = staged_source / "_unzipped_archives"

    while True:
        archives = find_zip_archives(staged_source)
        if not archives:
            return archive_count

        archive_path = archives[0]
        archive_count += 1
        extraction_directory = extraction_root / (
            f"{archive_count:04d}_{archive_path.stem}"
        )
        print(f"Extracting archive {archive_path.relative_to(staged_source)}")
        extract_zip_safely(archive_path, extraction_directory)
        archive_path.unlink()


def detect_raw_modalities(staged_source: Path) -> tuple[str, ...]:
    """Infer raw modalities from archive and extracted path names.

    This deliberately follows the existing modality checker's name-pattern
    approach. It does not inspect DICOM headers, so folders/archives whose
    names contain no modality label may not be identified.
    """
    path_labels = [path.name.casefold() for path in staged_source.rglob("*")]
    detected = []
    for modality, labels in RAW_MODALITY_LABELS.items():
        if modality == "T2":
            found = any(
                "t2" in name
                and "t2star" not in name
                and "t2*" not in name
                for name in path_labels
            )
        else:
            found = any(label in name for label in labels for name in path_labels)
        if found:
            detected.append(modality)
    return tuple(detected)


def detect_bids_modalities(session_directory: Path) -> tuple[str, ...]:
    """Identify modalities from NIfTI files present in a BIDS session folder."""
    if not session_directory.is_dir():
        return ()

    nifti_files = [
        path
        for path in session_directory.rglob("*")
        if path.is_file()
        and (path.name.endswith(".nii") or path.name.endswith(".nii.gz"))
    ]
    detected: list[str] = []
    if any(
        path.parent.name == "anat" and path.name.endswith("T1w.nii.gz")
        for path in nifti_files
    ):
        detected.append("T1")
    if any(
        path.parent.name == "anat" and path.name.endswith("T2w.nii.gz")
        for path in nifti_files
    ):
        detected.append("T2")
    if any(
        path.parent.name == "anat" and path.name.endswith("T2starw.nii.gz")
        for path in nifti_files
    ):
        detected.append("T2star")
    if any(
        path.parent.name == "dwi" and path.name.endswith("_dwi.nii.gz")
        for path in nifti_files
    ):
        detected.append("DWI")
    if any(path.parent.name == "func" for path in nifti_files):
        detected.append("FMRI")
    if any(
        path.parent.name == "anat"
        and any(label in path.name.casefold() for label in ("ihmt", "mtrmap", "qmt"))
        for path in nifti_files
    ):
        detected.append("IHMT")
    if any("qsm" in path.name.casefold() for path in nifti_files):
        detected.append("QSM")
    if any(
        path.parent.name == "perf" and "_asl" in path.name.casefold()
        for path in nifti_files
    ):
        detected.append("ASL")
    if any("mcdespot" in path.name.casefold() for path in nifti_files):
        detected.append("MCDESPOT")
    return tuple(detected)


def merge_files_size_only(source: Path, destination: Path) -> tuple[int, int]:
    """Copy changed files, skipping same-path files with matching sizes.

    This matches the relevant behavior of rsync --size-only: modification
    times do not cause a copy, and equal-size files are treated as unchanged.
    It does not delete destination files absent from source.
    """
    copied = 0
    skipped_same_size = 0

    for source_path in source.rglob("*"):
        relative_path = source_path.relative_to(source)
        destination_path = destination / relative_path
        if source_path.is_symlink():
            raise ValueError(f"Refusing to copy a symlinked BIDS output: {source_path}")
        if source_path.is_dir():
            destination_path.mkdir(parents=True, exist_ok=True)
            continue

        destination_path.parent.mkdir(parents=True, exist_ok=True)
        if (
            destination_path.is_file()
            and destination_path.stat().st_size == source_path.stat().st_size
        ):
            skipped_same_size += 1
            continue
        shutil.copy2(source_path, destination_path)
        copied += 1

    return copied, skipped_same_size


def convert_and_copy(
    job: ConversionJob, dcm2bids_executable: str
) -> ConversionResult:
    """Stage, convert, inventory, and merge one mapped session."""
    source_folder = job.source_directory / job.original_folder
    if job.notes:
        print(
            f"Mapping note for {job.subject}/{job.session}: {job.notes}\n"
            "Proceeding with the subject/session exactly as mapped."
        )

    raw_modalities: tuple[str, ...] = ()
    files_copied = 0
    files_skipped_same_size = 0
    error_message = ""
    destination_session = DESTINATION / job.subject / job.session

    try:
        if not source_folder.is_dir():
            raise FileNotFoundError(f"Source folder not found: {source_folder}")
        if source_folder.is_symlink():
            raise ValueError(f"Refusing to stage a symlinked source folder: {source_folder}")

        with tempfile.TemporaryDirectory(
            prefix=f"pdp-reconvert-{job.subject}-{job.session}-",
            dir=LOCAL_WORKSPACE,
        ) as temporary_directory:
            work_directory = Path(temporary_directory)
            staged_source = work_directory / "sourcedata" / job.original_folder
            staged_source.parent.mkdir(parents=True)

            print(f"Copying source data to local storage: {source_folder}")
            shutil.copytree(source_folder, staged_source, copy_function=shutil.copy2)

            archive_count = extract_all_archives(staged_source)
            raw_modalities = detect_raw_modalities(staged_source)
            print(f"Extracted {archive_count} ZIP archive(s).")
            print(f"Raw modalities identified from names: {', '.join(raw_modalities) or 'none'}")

            local_bids_output = work_directory / "bids-output"
            local_bids_output.mkdir()
            command = [
                dcm2bids_executable,
                "-d",
                str(staged_source),
                "-p",
                job.subject,
                "-s",
                job.session,
                "-c",
                str(DCM2BIDS_CONFIG),
                "-o",
                str(local_bids_output),
            ]
            print(f"Running dcm2bids for {job.subject}/{job.session}.")
            subprocess.run(command, check=True)

            converted_session = local_bids_output / job.subject / job.session
            if not converted_session.is_dir() or not any(converted_session.iterdir()):
                raise RuntimeError(
                    "dcm2bids completed without producing a non-empty session folder: "
                    f"{converted_session}"
                )

            destination_subject = DESTINATION / job.subject
            if destination_subject.is_symlink() or destination_session.is_symlink():
                raise ValueError(
                    f"Refusing to merge into a symlinked destination: {destination_subject}"
                )
            destination_session.mkdir(parents=True, exist_ok=True)
            files_copied, files_skipped_same_size = merge_files_size_only(
                converted_session, destination_session
            )
            print(
                f"Destination transfer: {files_copied} copied, "
                f"{files_skipped_same_size} skipped (same size)."
            )
    except (
        OSError,
        ValueError,
        RuntimeError,
        zipfile.BadZipFile,
        subprocess.CalledProcessError,
    ) as error:
        error_message = str(error)

    destination_modalities = detect_bids_modalities(destination_session)
    if error_message:
        status = "failed"
        print(
            f"FAILED {job.original_folder} -> {job.subject}/{job.session}: "
            f"{error_message}",
            file=sys.stderr,
        )
    else:
        missing_modalities = sorted(
            set(raw_modalities) - set(destination_modalities)
        )
        status = "converted"
        print(
            f"Destination modalities present: "
            f"{', '.join(destination_modalities) or 'none'}"
        )
        print(
            "Raw modalities not present in destination: "
            f"{', '.join(missing_modalities) or 'none'}"
        )

    return ConversionResult(
        status=status,
        raw_modalities=raw_modalities,
        destination_modalities=destination_modalities,
        files_copied=files_copied,
        files_skipped_same_size=files_skipped_same_size,
        error=error_message,
    )


def append_conversion_log(job: ConversionJob, result: ConversionResult) -> None:
    """Append one completed attempt to the persistent CSV run log."""
    missing_modalities = sorted(
        set(result.raw_modalities) - set(result.destination_modalities)
    )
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
        writer.writerow(
            {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "original_folder": job.original_folder,
                "subject": job.subject,
                "session": job.session,
                "status": result.status,
                "raw_modalities": ";".join(result.raw_modalities),
                "destination_modalities": ";".join(result.destination_modalities),
                "raw_modalities_missing_from_destination": ";".join(missing_modalities),
                "files_copied": result.files_copied,
                "files_skipped_same_size": result.files_skipped_same_size,
                "error": result.error,
            }
        )
        log_file.flush()


def load_successful_targets(log_file: Path) -> set[tuple[str, str]]:
    """Return BIDS subject/session targets with a prior successful conversion."""
    if not log_file.exists():
        return set()

    with log_file.open("r", newline="", encoding="utf-8-sig") as existing_log:
        reader = csv.DictReader(existing_log)
        required_columns = {"status", "subject", "session"}
        missing_columns = required_columns - set(reader.fieldnames or [])
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(f"Conversion log is missing required columns: {missing}")

        return {
            ((row.get("subject") or "").strip(), (row.get("session") or "").strip())
            for row in reader
            if (row.get("status") or "").strip() == "converted"
        }


def has_nifti_output(job: ConversionJob) -> bool:
    """Check that the mapped destination still contains converted NIfTI data."""
    session_directory = DESTINATION / job.subject / job.session
    if not session_directory.is_dir():
        return False
    return any(
        path.is_file()
        and (path.name.endswith(".nii") or path.name.endswith(".nii.gz"))
        for path in session_directory.rglob("*")
    )


def is_already_converted(
    job: ConversionJob, successful_targets: set[tuple[str, str]]
) -> bool:
    """Return whether a prior successful log entry still has NIfTI output."""
    return (
        (job.subject, job.session) in successful_targets
        and has_nifti_output(job)
    )


def skipped_result(job: ConversionJob, duplicate_row: bool) -> ConversionResult:
    """Create a logged result explaining why an already-converted row was skipped."""
    if duplicate_row:
        status = "skipped_duplicate_mapping"
        note = (
            "Not converted: this BIDS subject/session is a duplicate target in "
            "the study-code mapping CSV, and a successful conversion already exists."
        )
    else:
        status = "skipped_already_converted"
        note = (
            "Not converted: a successful conversion is already logged for this "
            "BIDS subject/session and its NIfTI output still exists."
        )
    destination_modalities = detect_bids_modalities(
        DESTINATION / job.subject / job.session
    )
    print(f"{status}: {job.subject}/{job.session}. {note}")
    return ConversionResult(
        status=status,
        raw_modalities=(),
        destination_modalities=destination_modalities,
        files_copied=0,
        files_skipped_same_size=0,
        error=note,
    )


def main() -> int:
    """Run the requested mapping checks and conversions."""
    arguments = parse_arguments()

    try:
        validate_fixed_paths()
        jobs, skipped_sessions = read_jobs(MAPPING_CSV, DESTINATION)
        successful_targets = load_successful_targets(LOG_FILE)
    except (OSError, ValueError) as error:
        print(f"Preflight failed: {error}", file=sys.stderr)
        return 1

    if arguments.limit is not None:
        jobs = jobs[: arguments.limit]

    print(f"Eligible sessions: {len(jobs)}")
    print(f"Skipped ignored mapping rows: {skipped_sessions}")
    source_directories = sorted({str(job.source_directory) for job in jobs})
    print(f"Source directories from mapping: {', '.join(source_directories)}")
    print(f"Local workspace: {LOCAL_WORKSPACE}")
    print(f"Config: {DCM2BIDS_CONFIG}")
    print(f"Destination: {DESTINATION}")
    print(f"Conversion log: {LOG_FILE}")
    print(
        "Destination behavior: skip same-path files with matching sizes; "
        "copy other files and leave unmatched older files in place."
    )

    missing_sources = [
        job.source_directory / job.original_folder
        for job in jobs
        if not is_already_converted(job, successful_targets)
        and not (job.source_directory / job.original_folder).is_dir()
    ]
    for source in missing_sources:
        print(f"Source folder not found: {source}", file=sys.stderr)

    prior_output_count = sum(
        1
        for job in jobs
        if is_already_converted(job, successful_targets)
    )

    if arguments.dry_run:
        print(
            f"Dry run complete: {len(jobs) - len(missing_sources)} source folder(s) "
            f"available; {len(missing_sources)} missing; "
            f"{prior_output_count} mapped row(s) already have successful output "
            "and will be skipped."
        )
        return 1 if missing_sources else 0

    dcm2bids_executable = shutil.which("dcm2bids")
    if dcm2bids_executable is None:
        print(
            "Preflight failed: dcm2bids is not available on PATH.",
            file=sys.stderr,
        )
        return 1

    converted_count = 0
    failed_count = 0
    skipped_count = 0
    seen_targets: set[tuple[str, str]] = set()
    for index, job in enumerate(jobs, start=1):
        print()
        print(f"[{index}/{len(jobs)}] Processing {job.subject}/{job.session}")
        target = (job.subject, job.session)
        duplicate_row = target in seen_targets
        seen_targets.add(target)

        if is_already_converted(job, successful_targets):
            result = skipped_result(job, duplicate_row)
        else:
            result = convert_and_copy(job, dcm2bids_executable)

        try:
            append_conversion_log(job, result)
        except OSError as error:
            failed_count += 1
            print(
                f"Could not write conversion log {LOG_FILE}: {error}",
                file=sys.stderr,
            )
            continue

        if result.status.startswith("skipped_"):
            skipped_count += 1
        elif result.status == "failed":
            failed_count += 1
        else:
            converted_count += 1
            successful_targets.add(target)

    print()
    print(
        f"Finished: {converted_count} converted, {failed_count} failed, "
        f"{skipped_count} already-converted/duplicate row(s) skipped, "
        f"{skipped_sessions} ignored mapping row(s) skipped."
    )
    return 1 if failed_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
