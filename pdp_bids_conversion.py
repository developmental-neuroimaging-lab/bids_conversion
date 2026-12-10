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
    --force SUB/SES Reconvert one session even if it is already converted.
                    Repeat the option for more sessions.
    --report        Summarize partial and failed sessions from the log. DICOM
                    shortfalls are listed from the log. Sessions that are
                    partial, failed, or missing a modality are copied locally,
                    unzipped, and checked for series with fewer images than
                    prescribed or gaps in InstanceNumber. A per-modality table
                    counts ZIP image datasets and how many were checked and
                    flagged. Nothing is converted.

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
conversion are left in place. On reruns, a mapping is skipped when its log row has status converted,
NIfTI output still exists, and no raw modality is missing without a note. A session whose converted output lacks some raw
modalities is recorded as partial and is retried on the next run. The only
exception is a note in the Bryce_followup column containing "<label> image
incomplete" for each missing modality (for example, "dwi acq-b900 image
incomplete, T1w image incomplete"). Sessions with noted modalities are skipped once their
other modalities are present. Sessions skipped this way do not add log rows, since a skip requires
an existing converted row. Attempts update their subject/session row in the CSV
log at LOG_FILE, which is rewritten atomically with all other rows preserved.
Each dcm2bids run is also saved to Z_logs-archive with a timestamp in its name.
The run stops before processing if a source directory is unreachable.

The mapping CSV must include the columns Source Directory, Original Folder
Name, Site, Subject Folder, Session Folder, and Notes. Source Directory is
an absolute directory path; the DICOM folder is its child named by Original
Folder Name.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pydicom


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
ARCHIVE_LOG_DIR = Path("/Volumes/BIDS/CL_PDP_2026-reconvert/code/Z_logs-archive")

REQUIRED_COLUMNS = {
    "Source Directory",
    "Original Folder Name",
    "Site",
    "Subject Folder",
    "Session Folder",
    "Notes",
}
SUBJECT_PATTERN = re.compile(r"sub-[A-Za-z0-9]+\Z")
SESSION_PATTERN = re.compile(r"ses-[A-Za-z0-9]+\Z")
IGNORED_SESSION_LABELS = {"dcm2bids-ignore", "ses-unsuccessful"}

# Modality labels are "<suffix> <entities>" with the datatype dropped and run-
# entities ignored, e.g. "dwi acq-b900" or "T1w rec-orig". Raw labels come from
# image archive names and destination labels from NIfTI names, so both use one
# vocabulary. The display order lists the labels from the 2026 dcm2bids config.
ASL_LABEL = "asl acq-casl_pcasl"
SCREEN_SAVE_LABEL = "screensave nuc-1H_voi-acc"
RAW_LABEL_ORDER = (
    "T1w",
    "T1w rec-pure",
    "T1w rec-orig",
    "T1w acq-ihmtraw",
    "T1w acq-sonicdl",
    "T2w",
    "T2w rec-orig",
    "T2starw rec-orig",
    "T2starw rec-filtered",
    "T2starw part-phase",
    "TB1map",
    "MTRmap acq-ihmt_rec-mtr",
    "MTRmap acq-ihmt_rec-ihmtr",
    "qMT acq-ihmt_rec-qmt",
    "qihMT acq-ihmt_rec-qihmt",
    "bold task-rest",
    "bold task-rest_acq-se3mm",
    "dwi acq-rpe",
    "dwi acq-b700",
    "dwi acq-b900",
    "dwi acq-b2000",
    "dwi acq-b3000_rec-gecorr",
    "dwi acq-b3000_rec-orig",
    "dwi acq-multishell_rec-gecorr",
    "dwi acq-multishell_rec-orig",
    ASL_LABEL,
    "asl rec-cbf",
    SCREEN_SAVE_LABEL,
)
# Entities that differ only by ORIG_ duplicates or gecorr re-reconstructions.
# They are dropped when matching a missing label against a user note.
DUPLICATE_RECON_ENTITIES = {"rec-orig", "rec-gecorr"}

LOG_COLUMNS = (
    "date_last_modified",
    "original_folder",
    "subject",
    "session",
    "status",
    "last_attempt_utc",
    "attempts",
    "raw_modalities",
    "destination_modalities",
    "raw_modalities_missing_from_destination",
    "incomplete_series",
    "images_suspected_incomplete",
    "files_copied",
    "files_skipped_same_size",
    "error",
    "dcm2bids_log",
)
# Manually maintained by the user. The script preserves this column and never writes it.
USER_NOTES_COLUMN = "Bryce_followup"
INCOMPLETE_NOTE_PATTERN = re.compile(r"^\s*(.+?)\s+image\s+incomplete\s*$", re.IGNORECASE)
# Written by the script (and by hand). Entries look like "dwi acq-b900 series 5", comma-separated.
SUSPECTED_COLUMN = "images_suspected_incomplete"
SUSPECTED_ENTRY_PATTERN = re.compile(r"^\s*(.+?)\s+series\s+(\d+)\s*$", re.IGNORECASE)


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
    incomplete_series: tuple[str, ...] = ()
    dcm2bids_log: str = ""


def parse_session_target(text: str) -> tuple[str, str]:
    """Parse a SUBJECT/SESSION value, such as sub-01/ses-01, for --force."""
    parts = [part.strip() for part in text.split("/")]
    if len(parts) != 2 or not all(parts):
        raise argparse.ArgumentTypeError(f"expected SUBJECT/SESSION, got {text!r}")
    return parts[0], parts[1]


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
    parser.add_argument(
        "--force",
        action="append",
        type=parse_session_target,
        default=[],
        metavar="SUB/SES",
        help="reconvert this session even if it is already converted (repeatable)",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="summarize partial, failed, and incomplete sessions from the log",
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
            session = (row.get("Session Folder") or "").strip()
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


def raw_label_from_stem(stem: str) -> str | None:
    """Return the modality label for one image archive name, or None if unconfigured.

    Names are "<series>-<description>", and ORIG_ duplicates share the
    description of their series. Screen Save is only returned here by name;
    session_raw_labels applies the PROBE pairing rule.
    """
    name = re.sub(r"^\d+-", "", stem)
    orig = name.startswith("ORIG_")
    if name.startswith(("SOURCE_", "._", ".DS")):
        return None
    if "Screen_Save" in name or "screen_save" in name:
        return SCREEN_SAVE_LABEL
    if "IHMT_RAGE" in name:
        if name.endswith("_MTR"):
            return "MTRmap acq-ihmt_rec-mtr"
        if name.endswith("_IHMTR"):
            return "MTRmap acq-ihmt_rec-ihmtr"
        if name.endswith("_qMT"):
            return "qMT acq-ihmt_rec-qmt"
        if name.endswith("_qIHMT"):
            return "qihMT acq-ihmt_rec-qihmt"
        return "T1w acq-ihmtraw"
    if "MPRAGE_DLS" in name:
        return "T1w acq-sonicdl"
    if name.startswith("ORIG_MODIFIED_T1"):
        return "T1w rec-orig"
    if name.startswith("PUMODIFIED_T1"):
        return "T1w rec-pure"
    if name.startswith("MODIFIED_T1"):
        return "T1w"
    if "Ax_T2_Anatomical_SPGR" in name:
        return "T2w"
    if name.startswith("ORIG_AXIAL_T2_FSE"):
        return "T2w rec-orig"
    if "Ax_T2__Phase_ART" in name or "Ax_T2*Phase" in name:
        return "T2starw part-phase"
    if "BRAVO" in name and "Ax" in name:
        return "T1w rec-orig" if orig else "T1w rec-pure"
    if "FILT_PHA" in name and "SWAN" in name:
        return "T2starw part-phase"
    if "SWAN" in name:
        return "T2starw rec-orig" if orig else "T2starw rec-filtered"
    if "SAG_B1map" in name:
        return "TB1map"
    if name.startswith("fMRI_RESTING_STATE"):
        return "bold task-rest"
    if name.startswith("SE_3MM_MB3_TR11"):
        return "bold task-rest_acq-se3mm"
    if "SSE_DTI" in name or "SSEDTI" in name or "REV_POL" in name or "HARDI_HB" in name:
        if "REV_POL" in name or ("SSEDTI" in name and "RPE" in name):
            return "dwi acq-rpe"
        if "SSE_DTI" in name:
            for b_value, label in (("b900", "dwi acq-b900"), ("b2000", "dwi acq-b2000"), ("b0700", "dwi acq-b700")):
                if b_value in name:
                    return label
            return None
        if "Multishell" in name:
            return "dwi acq-multishell_rec-orig" if orig else "dwi acq-multishell_rec-gecorr"
        if "b3000" in name:
            return "dwi acq-b3000_rec-orig" if orig else "dwi acq-b3000_rec-gecorr"
        return None
    if "3D_ASL" in name:
        return ASL_LABEL
    if "CBF" in name or "Cerebral_Blood_Flow" in name:
        return "asl rec-cbf"
    return None


def screen_save_pairs(stems: Iterable[str]) -> list[tuple[int, int]]:
    """Return (PROBE counter, Screen Save counter) pairs for one session.

    Follows pdp_copy_pfiles_raw_to_sourcedata: PROBE counter N pairs with a
    single archive N+20000, and Screen Save 20002 is always excluded.
    """
    by_counter: dict[int, list[str]] = {}
    for stem in stems:
        match = re.match(r"(\d+)-", stem)
        if match:
            by_counter.setdefault(int(match.group(1)), []).append(stem)
    pairs = []
    for counter, names in by_counter.items():
        if counter >= 20000 or not any("probe" in name.casefold() for name in names):
            continue
        target = counter + 20000
        if target != 20002 and len(by_counter.get(target, [])) == 1:
            pairs.append((counter, target))
    return pairs


def session_raw_labels(stems: Iterable[str]) -> tuple[str, ...]:
    """Return the sorted raw labels for one session's image archive names."""
    stems = list(stems)
    labels = {
        label
        for label in (raw_label_from_stem(stem) for stem in stems)
        if label and label != SCREEN_SAVE_LABEL
    }
    if screen_save_pairs(stems):
        labels.add(SCREEN_SAVE_LABEL)
    return tuple(sorted(labels, key=label_sort_key))


def archive_label(stem: str, session_stems: Iterable[str]) -> str | None:
    """Return one archive's label, applying the session-level Screen Save pairing."""
    label = raw_label_from_stem(stem)
    if label:
        return label
    counter = re.match(r"(\d+)-", stem)
    if counter and int(counter.group(1)) in {target for _, target in screen_save_pairs(session_stems)}:
        return SCREEN_SAVE_LABEL
    return None


def label_sort_key(label: str) -> tuple[int, str]:
    """Sort known labels in RAW_LABEL_ORDER, then any others alphabetically."""
    if label in RAW_LABEL_ORDER:
        return (RAW_LABEL_ORDER.index(label), label)
    return (len(RAW_LABEL_ORDER), label)


def detect_raw_modalities(staged_source: Path) -> tuple[str, ...]:
    """Infer raw modality labels from the archives extracted for one session.

    Extraction folders are named NNNN_<archive stem>, so the leading counter is
    removed to recover each archive's original name.
    """
    extraction_root = staged_source / "_unzipped_archives"
    if not extraction_root.is_dir():
        return ()
    stems = [re.sub(r"^\d{4}_", "", path.name) for path in extraction_root.iterdir()]
    return session_raw_labels(stems)


def destination_label(nifti_path: Path) -> str:
    """Return the modality label for one NIfTI file in a BIDS session.

    The label is the suffix plus entities in file order, with run- entities
    dropped, because dcm2bids adds run- only when a type repeats in a session.
    """
    name = nifti_path.name
    stem = name[: -len(".nii.gz")] if name.endswith(".nii.gz") else name[: -len(".nii")]
    parts = stem.split("_")
    suffix = parts[-1]
    entities = [part for part in parts[2:-1] if not part.startswith("run-")]
    if suffix == "asl":
        if any(entity.startswith(("acq-casl", "acq-pcasl")) for entity in entities):
            return ASL_LABEL
        if "rec-cbf" in entities:
            return "asl rec-cbf"
    return " ".join(filter(None, [suffix, "_".join(entities)]))


def destination_labels(session_directory: Path) -> tuple[str, ...]:
    """Return the sorted destination modality labels present in a BIDS session."""
    if not session_directory.is_dir():
        return ()
    return tuple(
        sorted(
            {
                destination_label(path)
                for path in session_directory.rglob("*")
                if path.is_file()
                and (path.name.endswith(".nii") or path.name.endswith(".nii.gz"))
            },
            key=label_sort_key,
        )
    )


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


def inspect_dicom_series(source_folder: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Check DICOM series for shortfalls and gaps in slice numbering.

    Returns (short_series, gap_findings). A series is short when it has fewer
    images than Images in Acquisition (0020,1002) prescribes; series without
    that attribute are not judged short. A gap is a missing InstanceNumber
    (0020,0013) between the lowest and highest number in a series. Gaps can
    indicate missing slices, but not every vendor numbers slices sequentially.
    """
    counts: dict[str, int] = {}
    prescribed: dict[str, int] = {}
    descriptions: dict[str, str] = {}
    instance_numbers: dict[str, set[int]] = {}
    for path in source_folder.rglob("*"):
        if not path.is_file():
            continue
        try:
            dataset = pydicom.dcmread(path, stop_before_pixels=True, force=True)
        except Exception:  # Non-DICOM files, such as JSON sidecars, are not series members.
            continue
        series_uid = str(getattr(dataset, "SeriesInstanceUID", ""))
        if not series_uid:
            continue
        counts[series_uid] = counts.get(series_uid, 0) + 1
        descriptions.setdefault(
            series_uid, str(getattr(dataset, "SeriesDescription", "")) or series_uid
        )
        images = getattr(dataset, "ImagesInAcquisition", None)
        if images not in (None, ""):
            prescribed[series_uid] = max(prescribed.get(series_uid, 0), int(images))
        try:
            instance_numbers.setdefault(series_uid, set()).add(int(dataset.InstanceNumber))
        except (AttributeError, TypeError, ValueError):
            pass

    short_series = tuple(
        sorted(
            {
                descriptions[series_uid]
                for series_uid, expected in prescribed.items()
                if counts[series_uid] < expected
            }
        )
    )
    gap_findings = []
    for series_uid, numbers in instance_numbers.items():
        if len(numbers) < 2:
            continue
        missing = set(range(min(numbers), max(numbers) + 1)) - numbers
        if missing:
            gap_findings.append(
                f"{descriptions[series_uid]}: {len(missing)} InstanceNumber value(s) "
                f"missing between {min(numbers)} and {max(numbers)}"
            )
    return short_series, tuple(sorted(gap_findings))


def convert_and_copy(
    job: ConversionJob,
    dcm2bids_executable: str,
    acknowledged: set[str],
    excluded_series: set[str],
) -> ConversionResult:
    """Stage, convert, inventory, and merge one mapped session.

    acknowledged holds modalities the user marked "<MODALITY> image incomplete"
    or that have a suspected series; a missing modality in that set does not
    leave the session partial. excluded_series holds series numbers whose ZIPs
    are left out of the local copy.
    """
    source_folder = job.source_directory / job.original_folder
    if job.notes:
        print(
            f"Mapping note for {job.subject}/{job.session}: {job.notes}\n"
            "Proceeding with the subject/session exactly as mapped."
        )

    raw_modalities: tuple[str, ...] = ()
    incomplete_series: tuple[str, ...] = ()
    slice_gaps: tuple[str, ...] = ()
    dcm2bids_log = ""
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
            skipped_archives: list[str] = []

            def ignore_suspected_archives(_directory: str, names: list[str]) -> list[str]:
                ignored = [
                    name
                    for name in names
                    if name.lower().endswith(".zip")
                    and archive_series_number(Path(name).stem) in excluded_series
                ]
                skipped_archives.extend(ignored)
                return ignored

            shutil.copytree(
                source_folder,
                staged_source,
                copy_function=shutil.copy2,
                ignore=ignore_suspected_archives,
            )
            if skipped_archives:
                print(
                    "Skipping ZIP(s) marked in images_suspected_incomplete: "
                    + ", ".join(sorted(skipped_archives))
                )

            archive_count = extract_all_archives(staged_source)
            raw_modalities = detect_raw_modalities(staged_source)
            print(f"Extracted {archive_count} ZIP archive(s).")
            print(f"Raw modalities identified from names: {', '.join(raw_modalities) or 'none'}")
            incomplete_series, slice_gaps = inspect_dicom_series(staged_source)
            print(f"Incomplete DICOM series: {'; '.join(incomplete_series) or 'none'}")
            if slice_gaps:
                print(f"DICOM slice gaps: {'; '.join(slice_gaps)}")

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
            ARCHIVE_LOG_DIR.mkdir(parents=True, exist_ok=True)
            archive_log = ARCHIVE_LOG_DIR / (
                f"{job.subject}_{job.session}_{datetime.now().strftime('%Y%m%d-%H%M%S')}.log"
            )
            dcm2bids_log = str(archive_log)
            print(f"Running dcm2bids for {job.subject}/{job.session}. Log: {archive_log}")
            with archive_log.open("w", encoding="utf-8") as output:
                output.write(
                    f"Source: {source_folder}\n"
                    f"Raw modalities: {', '.join(raw_modalities) or 'none'}\n"
                    f"Incomplete DICOM series: {'; '.join(incomplete_series) or 'none'}\n"
                    f"DICOM slice gaps: {'; '.join(slice_gaps) or 'none'}\n\n"
                )
                output.flush()
                subprocess.run(
                    command, check=True, stdout=output, stderr=subprocess.STDOUT
                )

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

    destination_modalities = destination_labels(destination_session)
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
        unexplained = [
            modality for modality in missing_modalities if modality_key(modality) not in acknowledged
        ]
        status = "partial" if unexplained else "converted"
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
        incomplete_series=incomplete_series,
        dcm2bids_log=dcm2bids_log,
    )


def read_conversion_log() -> tuple[list[str], dict[tuple[str, str], dict[str, str]]]:
    """Load the run log keyed by subject/session, creating a schema if absent.

    If a subject/session appears more than once, the most recent row is kept
    and any distinct user notes from earlier rows are joined onto it.
    """
    if not LOG_FILE.exists() or LOG_FILE.stat().st_size == 0:
        return [*LOG_COLUMNS, USER_NOTES_COLUMN], {}

    with LOG_FILE.open("r", newline="", encoding="utf-8-sig") as log_file:
        reader = csv.DictReader(log_file)
        fieldnames = list(reader.fieldnames or [])
        missing_columns = {"subject", "session", "status"} - set(fieldnames)
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(f"Conversion log is missing required columns: {missing}")

        # Logs written before the rename carry the old timestamp_utc header.
        legacy_timestamp = "timestamp_utc" in fieldnames and "date_last_modified" not in fieldnames
        if legacy_timestamp:
            fieldnames[fieldnames.index("timestamp_utc")] = "date_last_modified"

        rows: dict[tuple[str, str], dict[str, str]] = {}
        collapsed = 0
        for row in reader:
            if legacy_timestamp:
                row["date_last_modified"] = row.pop("timestamp_utc", "")
            key = ((row.get("subject") or "").strip(), (row.get("session") or "").strip())
            if key in rows:
                collapsed += 1
                earlier_notes = rows[key].get(USER_NOTES_COLUMN) or ""
                later_notes = row.get(USER_NOTES_COLUMN) or ""
                row[USER_NOTES_COLUMN] = " | ".join(
                    dict.fromkeys(note for note in (earlier_notes, later_notes) if note.strip())
                )
            rows[key] = row

    fieldnames += [column for column in LOG_COLUMNS if column not in fieldnames]
    if USER_NOTES_COLUMN not in fieldnames:
        fieldnames.append(USER_NOTES_COLUMN)
    if collapsed:
        print(f"Conversion log: collapsed {collapsed} duplicate subject/session row(s).")
    return fieldnames, rows


def write_conversion_log(
    fieldnames: list[str], rows: dict[tuple[str, str], dict[str, str]]
) -> None:
    """Rewrite the log atomically, preserving columns the script does not own."""
    temporary_log = LOG_FILE.with_name(LOG_FILE.name + ".tmp")
    with temporary_log.open("w", newline="", encoding="utf-8") as log_file:
        writer = csv.DictWriter(log_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows.values())
    os.replace(temporary_log, LOG_FILE)


def record_session_state(
    rows: dict[tuple[str, str], dict[str, str]],
    fieldnames: list[str],
    job: ConversionJob,
    result: ConversionResult,
) -> None:
    """Update one subject/session row with the latest attempt and dataset state.

    Skipped sessions leave the attempt fields alone and only refresh the
    destination-derived columns. The date is updated only when files were
    written to the destination. The user notes column is never modified.
    """
    key = (job.subject, job.session)
    row = rows.setdefault(key, {name: "" for name in fieldnames})
    row["subject"] = job.subject
    row["session"] = job.session

    if result.files_copied > 0:
        row["date_last_modified"] = datetime.now(timezone.utc).isoformat()

    if not result.status.startswith("skipped_"):
        raw_modalities = result.raw_modalities or tuple(
            modality
            for modality in (row.get("raw_modalities") or "").split(";")
            if modality
        )
        row.update(
            {
                "original_folder": job.original_folder,
                "status": result.status,
                "raw_modalities": ";".join(raw_modalities),
                "files_copied": str(result.files_copied),
                "files_skipped_same_size": str(result.files_skipped_same_size),
                "error": result.error,
                "last_attempt_utc": datetime.now(timezone.utc).isoformat(),
                "attempts": str(int(row.get("attempts") or 0) + 1),
                "incomplete_series": ";".join(result.incomplete_series),
                "dcm2bids_log": result.dcm2bids_log,
            }
        )

    raw_modalities = [
        modality for modality in (row.get("raw_modalities") or "").split(";") if modality
    ]
    destination_modalities = destination_labels(DESTINATION / job.subject / job.session)
    row["destination_modalities"] = ";".join(destination_modalities)
    row["raw_modalities_missing_from_destination"] = ";".join(
        sorted(set(raw_modalities) - set(destination_modalities))
    )
    rows[key] = row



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


def modality_key(label: str) -> str:
    """Normalize a label so ORIG_ and gecorr copies of one series share a key.

    For example, "dwi acq-multishell_rec-orig" and "dwi acq-multishell_rec-gecorr"
    both become "dwi acq-multishell".
    """
    suffix, _, entities = label.strip().partition(" ")
    kept = [
        entity
        for entity in entities.split("_")
        if entity and entity not in DUPLICATE_RECON_ENTITIES
    ]
    return " ".join(filter(None, [suffix, "_".join(kept)])).casefold()


def acknowledged_modalities(note: str) -> set[str]:
    """Return modality keys the user marked as "<modality> image incomplete".

    The note is split on commas, semicolons, and pipes, so several entries can
    share one cell, e.g. "dwi acq-b900 image incomplete, T2w image incomplete".
    """
    keys = set()
    for part in re.split(r"[,;|]", note or ""):
        match = INCOMPLETE_NOTE_PATTERN.match(part)
        if match:
            keys.add(modality_key(match.group(1)))
    return keys


def parse_suspected_series(text: str) -> list[tuple[str, str]]:
    """Parse "<modality> series <number>" entries into (modality key, number) pairs.

    "dwi acq-b900 series 5" yields ("dwi acq-b900", "5").
    """
    entries = []
    for part in (text or "").split(","):
        match = SUSPECTED_ENTRY_PATTERN.match(part)
        if match:
            entries.append((modality_key(match.group(1)), str(int(match.group(2)))))
    return entries


def archive_series_number(stem: str) -> str | None:
    """Return the series number an image archive belongs to.

    Archives are named "<series>-<description>". ORIG_ duplicates are named
    "<series>10-ORIG_<description>" (e.g. 310-ORIG_ belongs to series 3).
    """
    match = re.match(r"(\d+)-", stem)
    if match is None:
        return None
    number = int(match.group(1))
    if "ORIG_" in stem and number >= 100:
        return str(number // 100)
    return str(number)


def suspected_series_numbers(row: dict[str, str]) -> set[str]:
    """Series numbers the user or a --report run marked as incomplete."""
    return {number for _, number in parse_suspected_series(row.get(SUSPECTED_COLUMN) or "")}


def acknowledged_for_row(row: dict[str, str]) -> set[str]:
    """Modalities excused from retry: noted as incomplete, or with a suspected series."""
    suspected = {modality for modality, _ in parse_suspected_series(row.get(SUSPECTED_COLUMN) or "")}
    return acknowledged_modalities(row.get(USER_NOTES_COLUMN) or "") | suspected


def unacknowledged_missing(row: dict[str, str]) -> list[str]:
    """List raw modalities missing from the destination with no user note."""
    acknowledged = acknowledged_for_row(row)
    missing = [
        modality.strip()
        for modality in (row.get("raw_modalities_missing_from_destination") or "").split(";")
        if modality.strip()
    ]
    return [modality for modality in missing if modality_key(modality) not in acknowledged]


def is_already_converted(
    job: ConversionJob,
    successful_targets: set[tuple[str, str]],
    log_rows: dict[tuple[str, str], dict[str, str]],
) -> bool:
    """Return whether a prior successful log entry still needs no reconversion."""
    key = (job.subject, job.session)
    return (
        key in successful_targets
        and has_nifti_output(job)
        and not unacknowledged_missing(log_rows.get(key, {}))
    )


def skipped_result(job: ConversionJob) -> ConversionResult:
    """Describe a session that is not reconverted, for console output only."""
    status = "skipped_already_converted"
    print(
        f"{status}: {job.subject}/{job.session}. Not converted: a successful "
        "conversion is already logged for this BIDS subject/session and its "
        "NIfTI output still exists."
    )
    return ConversionResult(
        status=status,
        raw_modalities=(),
        destination_modalities=(),
        files_copied=0,
        files_skipped_same_size=0,
    )


def print_report(rows: dict[tuple[str, str], dict[str, str]]) -> None:
    """Print sessions that are partial, failed, or have incomplete DICOM series."""
    attention = [
        row
        for row in rows.values()
        if (row.get("status") or "").strip() in {"partial", "failed"}
        or (row.get("incomplete_series") or "").strip()
    ]
    attention.sort(key=lambda row: ((row.get("subject") or ""), (row.get("session") or "")))
    print(f"Sessions needing attention: {len(attention)}")
    for row in attention:
        print()
        print(
            f"{row.get('subject')}/{row.get('session')}: status={row.get('status')}, "
            f"attempts={row.get('attempts') or 0}, "
            f"last attempt={row.get('last_attempt_utc') or 'never'}"
        )
        print(
            "  Missing from destination: "
            f"{row.get('raw_modalities_missing_from_destination') or 'none'}"
        )
        print(
            "  Incomplete DICOM series: "
            f"{(row.get('incomplete_series') or 'none').replace(';', '; ')}"
        )
        if row.get(SUSPECTED_COLUMN):
            print(f"  Marked incomplete in images_suspected_incomplete: {row[SUSPECTED_COLUMN]}")
        if row.get("error"):
            print(f"  Error: {row['error']}")
        if row.get("dcm2bids_log"):
            print(f"  dcm2bids log: {row['dcm2bids_log']}")


def inspect_source_folder(
    source_folder: Path, modalities: set[str], excluded_series: set[str]
) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
    """Copy the ZIPs for the given modalities locally, extract them, and inspect each one.

    An empty modalities set selects every ZIP. ZIPs whose series is already in
    excluded_series are not copied. Returns (archive_stem, short_series,
    slice_gaps) for every copied archive. The source on the volume is only read.
    Copying first avoids many small reads over SMB, and the temporary copy is
    removed when the check finishes.
    """
    stems = [archive.stem for archive in find_zip_archives(source_folder)]
    selected = [
        archive
        for archive in find_zip_archives(source_folder)
        if (not modalities or modality_key(archive_label(archive.stem, stems) or "") in modalities)
        and archive_series_number(archive.stem) not in excluded_series
    ]
    with tempfile.TemporaryDirectory(
        prefix="pdp-report-", dir=LOCAL_WORKSPACE
    ) as temporary_directory:
        staged_source = Path(temporary_directory) / source_folder.name
        staged_source.mkdir(parents=True)
        for archive in selected:
            staged_archive = staged_source / archive.relative_to(source_folder)
            staged_archive.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(archive, staged_archive)
        extract_all_archives(staged_source)
        extraction_root = staged_source / "_unzipped_archives"
        if not extraction_root.is_dir():
            return []
        findings = []
        for extracted in sorted(extraction_root.iterdir()):
            # Extraction folders are named NNNN_<archive stem>.
            short_series, slice_gaps = inspect_dicom_series(extracted)
            findings.append((extracted.name.split("_", 1)[1], short_series, slice_gaps))
        return findings


def flag_archive_in_log(row: dict[str, str], stem: str) -> tuple[bool, str]:
    """Add "<MODALITY> series <N>" for an archive with errors to the session's log row.

    Existing entries are kept and the new one is appended after a comma.
    Returns (row_changed, note_for_terminal).
    """
    label = raw_label_from_stem(stem)
    number = archive_series_number(stem)
    if not label or number is None:
        return False, "<--- not added to images_suspected_incomplete: no modality label or series number in name"
    existing = (row.get(SUSPECTED_COLUMN) or "").strip()
    if (modality_key(label), number) in parse_suspected_series(existing):
        return False, "<--- already listed in images_suspected_incomplete"
    row[SUSPECTED_COLUMN] = f"{existing}, {label} series {number}" if existing else f"{label} series {number}"
    return True, "<--- note added to images_suspected_incomplete in conversion log"


def print_dicom_findings(
    jobs: list[ConversionJob],
    rows: dict[tuple[str, str], dict[str, str]],
    fieldnames: list[str],
) -> list[tuple[str, str, str, bool, str]]:
    """Report DICOM shortfalls for sessions that need attention.

    Sessions that are partial or failed, or that have a missing modality without
    a note, are rescanned. Only ZIPs whose names match their recorded missing
    modalities are copied locally and unzipped. ZIPs already marked in
    images_suspected_incomplete are not re-checked. Other sessions reuse the
    incomplete-series list recorded in the log by their last conversion.

    ZIPs with errors are added to images_suspected_incomplete and the log is
    rewritten once at the end if anything changed.

    Returns (subject, session, archive_stem, has_errors, log_note) for each ZIP
    that was opened during the rescan.
    """
    checked: list[tuple[str, str, str, bool, str]] = []
    log_changed = False
    print()
    print("DICOM findings:")
    candidates = [
        job
        for job in sorted(jobs, key=lambda job: (job.subject, job.session))
        if (job.subject, job.session) in rows
        and (
            (rows[(job.subject, job.session)].get("status") or "").strip() in {"partial", "failed"}
            or unacknowledged_missing(rows[(job.subject, job.session)])
        )
    ]
    flagged = 0
    for job in sorted(jobs, key=lambda job: (job.subject, job.session)):
        row = rows.get((job.subject, job.session))
        if row is None or job in candidates:
            continue
        logged = [series for series in (row.get("incomplete_series") or "").split(";") if series]
        suspected = [entry for entry in (row.get(SUSPECTED_COLUMN) or "").split(",") if entry.strip()]
        if logged or suspected:
            flagged += 1
            print(f"{job.subject}/{job.session} (from log):")
            for series in logged:
                print(f"  Short series (fewer images than prescribed): {series}")
            for entry in suspected:
                print(f"  Marked incomplete in images_suspected_incomplete: {entry.strip()}")

    print(f"Rescanning {len(candidates)} session(s) with partial/failed status or missing modalities.")
    print("Only ZIPs for each session's missing modalities are copied locally and unzipped.")
    unreachable = 0
    for index, job in enumerate(candidates, start=1):
        source = job.source_directory / job.original_folder
        print(f"  [{index}/{len(candidates)}] {job.subject}/{job.session}", flush=True)
        if not source.is_dir():
            unreachable += 1
            print("    Source folder not reachable.")
            continue
        row = rows[(job.subject, job.session)]
        missing_labels = [
            modality.strip()
            for modality in (row.get("raw_modalities_missing_from_destination") or "").split(";")
            if modality.strip()
        ]
        modalities = {modality_key(modality) for modality in missing_labels}
        excluded = suspected_series_numbers(row)
        print(
            "    Copying ZIPs for: "
            + (", ".join(missing_labels) if missing_labels else "all (no missing modalities recorded)")
        )
        try:
            marked = [
                archive.name
                for archive in find_zip_archives(source)
                if archive_series_number(archive.stem) in excluded
            ]
            for name in marked:
                print(f"    {name}: marked incomplete in images_suspected_incomplete; not re-checked")
            archives = inspect_source_folder(source, modalities, excluded)
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            unreachable += 1
            print(f"    Could not inspect source folder: {error}")
            continue
        session_flagged = False
        for stem, short_series, slice_gaps in archives:
            has_errors = bool(short_series or slice_gaps)
            note = ""
            for series in short_series:
                print(f"    {stem}: short series (fewer images than prescribed): {series}")
            for gap in slice_gaps:
                print(f"    {stem}: possible missing slices: {gap}")
            if has_errors:
                session_flagged = True
                changed, note = flag_archive_in_log(row, stem)
                log_changed = log_changed or changed
                print(f"    {stem}.zip {note}")
            else:
                print(f"    {stem}: no short series or slice gaps detected")
            checked.append((job.subject, job.session, stem, has_errors, note))
        if session_flagged:
            flagged += 1
    if log_changed:
        try:
            write_conversion_log(fieldnames, rows)
            print("Conversion log updated: images_suspected_incomplete.")
        except OSError as error:
            print(f"Could not write conversion log {LOG_FILE}: {error}", file=sys.stderr)
    print(
        f"DICOM findings: {flagged} session(s) flagged; "
        f"{unreachable} candidate source folder(s) could not be checked."
    )
    return checked


def print_modality_summary(
    jobs: list[ConversionJob], checked: list[tuple[str, str, str, bool, str]]
) -> None:
    """Count ZIP image datasets per modality and how many were found to have errors.

    ZIP names are listed in each mapped session folder without opening the
    archives. Only ZIPs opened by print_dicom_findings can have an error status.
    """
    inspected = {
        (subject, session, stem): has_errors
        for subject, session, stem, has_errors, _ in checked
    }
    totals = {
        label: {"zips": 0, "orig": 0, "checked": 0, "errors": 0}
        for label in RAW_LABEL_ORDER
    }
    unlabeled = 0
    unreachable = 0
    for job in jobs:
        folder = job.source_directory / job.original_folder
        if not folder.is_dir():
            unreachable += 1
            continue
        archives = sorted(folder.glob("*.zip"))
        stems = [archive.stem for archive in archives]
        for archive in archives:
            label = archive_label(archive.stem, stems)
            if not label:
                unlabeled += 1
                continue
            counts = totals.setdefault(label, {"zips": 0, "orig": 0, "checked": 0, "errors": 0})
            status = inspected.get((job.subject, job.session, archive.stem))
            counts["zips"] += 1
            counts["orig"] += "ORIG_" in archive.stem
            if status is not None:
                counts["checked"] += 1
                counts["errors"] += status

    width = max([len("Modality"), *(len(label) for label in totals)]) + 2
    print()
    print("Image datasets (ZIPs) by modality across mapped sessions:")
    print(f"  {'Modality':<{width}}{'ZIPs':>7}{'ORIG copies':>13}{'Checked':>9}{'With errors':>13}")
    for label, counts in sorted(totals.items(), key=lambda item: label_sort_key(item[0])):
        print(
            f"  {label:<{width}}{counts['zips']:>7}{counts['orig']:>13}"
            f"{counts['checked']:>9}{counts['errors']:>13}"
        )
    print(f"  ZIPs matching no modality label: {unlabeled}")
    print(f"  Session source folders not reachable: {unreachable}")
    print(
        "  Checked = ZIPs opened in rescanned sessions. ORIG copies are duplicate "
        "exports of a series, so one series can be counted more than once."
    )
    flagged_archives = sorted(
        (subject, session, f"{stem}.zip", note)
        for subject, session, stem, has_errors, note in checked
        if has_errors
    )
    print()
    print(f"ZIPs with errors ({len(flagged_archives)}):")
    for subject, session, archive_name, note in flagged_archives:
        print(f"  {subject}/{session}/{archive_name} {note}".rstrip())


def main() -> int:
    """Run the requested mapping checks and conversions."""
    arguments = parse_arguments()

    try:
        validate_fixed_paths()
        jobs, skipped_sessions = read_jobs(MAPPING_CSV, DESTINATION)
        log_fieldnames, log_rows = read_conversion_log()
    except (OSError, ValueError) as error:
        print(f"Preflight failed: {error}", file=sys.stderr)
        return 1

    if arguments.report:
        print_report(log_rows)
        checked = print_dicom_findings(jobs, log_rows, log_fieldnames)
        print_modality_summary(jobs, checked)
        return 0

    unreachable = sorted(
        {str(job.source_directory) for job in jobs if not job.source_directory.is_dir()}
    )
    if unreachable:
        print(
            f"Preflight failed: source directory not reachable: {', '.join(unreachable)}",
            file=sys.stderr,
        )
        return 1

    successful_targets = {
        key
        for key, row in log_rows.items()
        if (row.get("status") or "").strip() in {"converted", "partial"}
    }
    successful_targets -= set(arguments.force)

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
        if not is_already_converted(job, successful_targets, log_rows)
        and not (job.source_directory / job.original_folder).is_dir()
    ]
    for source in missing_sources:
        print(f"Source folder not found: {source}", file=sys.stderr)

    prior_output_count = sum(
        1
        for job in jobs
        if is_already_converted(job, successful_targets, log_rows)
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
    partial_count = 0
    failed_count = 0
    skipped_count = 0
    for index, job in enumerate(jobs, start=1):
        print()
        print(f"[{index}/{len(jobs)}] Processing {job.subject}/{job.session}")
        target = (job.subject, job.session)

        if is_already_converted(job, successful_targets, log_rows):
            result = skipped_result(job)
        else:
            row = log_rows.get(target, {})
            result = convert_and_copy(
                job,
                dcm2bids_executable,
                acknowledged_for_row(row),
                suspected_series_numbers(row),
            )

        try:
            record_session_state(log_rows, log_fieldnames, job, result)
            write_conversion_log(log_fieldnames, log_rows)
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
        elif result.status == "partial":
            partial_count += 1
            successful_targets.add(target)
        else:
            converted_count += 1
            successful_targets.add(target)

    print()
    print(
        f"Finished: {converted_count} converted, {partial_count} partial, "
        f"{failed_count} failed, "
        f"{skipped_count} already-converted row(s) skipped, "
        f"{skipped_sessions} ignored mapping row(s) skipped."
    )
    return 1 if failed_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
