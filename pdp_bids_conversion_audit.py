#!/usr/bin/env python3
"""Audit PDP DICOM ZIP series against the configured BIDS session outputs.

The script reads one DICOM header per ZIP and existing BIDS JSON sidecars. It
does not convert, rename, or modify any source or destination images. The
multi-sheet Excel report is overwritten at each run.

Raw and destination modality labels use the same functions as
pdp_bids_conversion.py: raw labels come from ZIP filenames (raw_label_from_stem)
and destination labels come from NIfTI filenames (destination_label). PROBE and
Screen Save are counted separately.

SeriesDescription matches identify config candidates. Other config criteria
are checked against existing sidecars; when output is missing, those criteria
are reported as unresolved rather than inferred from raw DICOM.

PROBE and Screen Save source counts use archive filenames and are compared
against `_svs.7` and `_screensave.nii.gz` files in the session `mrs` folder.
Screen Save archive 20002 is excluded.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import importlib.util
import json
import re
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from volume_checks import report_unavailable_volumes

from pdp_bids_conversion import (
    SCREEN_SAVE_LABEL,
    acknowledged_for_row,
    archive_series_number,
    destination_label,
    label_sort_key,
    modality_key,
    raw_label_from_stem,
    read_conversion_log,
    suspected_series_numbers,
)


MAPPING_CSV = Path(
    "/Volumes/BIDS/CL_PDP_2026-reconvert/sourcedata/"
    "PDP_study-code_sub-ses_mapping_20261126.csv"
)
CONFIG_FILE = Path(
    "/Volumes/BIDS/CL_PDP_2026-reconvert/code/20261120_pdp_YYC_3m5y.json"
)
BIDS_ROOT = Path("/Volumes/BIDS/CL_PDP_2026-reconvert/site-Calgary")
REPORT_FILE = Path(
    "/Volumes/BIDS/CL_PDP_2026-reconvert/code/"
    "bids_pdp-reconvert_2026_audit.xlsx"
)

REQUIRED_MAPPING_COLUMNS = {
    "Source Directory",
    "Original Folder Name",
    "Subject Folder",
    "Session Folder",
}
IGNORED_SESSIONS = {"dcm2bids-ignore", "ses-unsuccessful"}
SUBJECT_RE = re.compile(r"sub-[A-Za-z0-9]+\Z")
SESSION_RE = re.compile(r"ses-[A-Za-z0-9]+\Z")
ARCHIVE_NUMBER_RE = re.compile(r"^(\d+)-")
LOCALIZER_NUMBER = 20002
PROBE_LABEL = "PROBE"

REPORT_COLUMNS = (
    "timestamp_utc",
    "mapping_row",
    "subject",
    "session",
    "source_archive",
    "archive_order",
    "series_number",
    "series_description",
    "series_modalities",
    "raw_modalities",
    "destination_modalities",
    "raw_modalities_missing_from_destination",
    "missing_explained_by_conversion_log",
    "config_rule_ids",
    "matched_config_rule_ids",
    "missing_config_rule_ids",
    "destination_files",
    "probe_source_count",
    "probe_svs_pfile_count",
    "probe_status",
    "screen_save_source_count",
    "screen_save_nifti_count",
    "screen_save_status",
    "status",
    "notes",
)
SESSION_SUMMARY_COLUMNS = (
    "raw_modalities",
    "destination_modalities",
    "raw_modalities_missing_from_destination",
    "missing_explained_by_conversion_log",
    "probe_source_count",
    "probe_svs_pfile_count",
    "probe_status",
    "screen_save_source_count",
    "screen_save_nifti_count",
    "screen_save_status",
)


@dataclass(frozen=True)
class Job:
    row: int
    source_directory: Path | None
    original_folder: str
    subject: str
    session: str
    ignored: bool


@dataclass(frozen=True)
class Rule:
    rule_id: str
    datatype: str
    suffix: str
    criteria: dict[str, object]


@dataclass(frozen=True)
class Series:
    archive: Path
    archive_order: int | None
    number: int | None
    description: str
    error: str = ""


@dataclass(frozen=True)
class BidsImage:
    path: Path
    metadata: dict[str, object] | None


@dataclass(frozen=True)
class CountAudit:
    source_count: int
    destination_count: int
    status: str


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inventory PDP DICOM ZIPs and audit configured BIDS outputs."
    )
    return parser.parse_args()


def read_jobs(path: Path) -> list[Job]:
    with path.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        missing = REQUIRED_MAPPING_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Mapping CSV is missing: {', '.join(sorted(missing))}")
        jobs = []
        for index, row in enumerate(reader, start=2):
            source = (row.get("Source Directory") or "").strip()
            session = (row.get("Session Folder") or "").strip()
            jobs.append(
                Job(
                    row=index,
                    source_directory=Path(source) if source else None,
                    original_folder=(row.get("Original Folder Name") or "").strip(),
                    subject=(row.get("Subject Folder") or "").strip(),
                    session=session,
                    ignored=session.casefold() in IGNORED_SESSIONS,
                )
            )
        return jobs


def read_rules(path: Path) -> list[Rule]:
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not isinstance(config.get("descriptions"), list):
        raise ValueError("Config must be a JSON object with a descriptions list.")

    rules = []
    for index, item in enumerate(config["descriptions"], start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Config description #{index} is not an object.")
        criteria = item.get("criteria")
        if (
            not isinstance(criteria, dict)
            or "SeriesDescription" not in criteria
            or not item.get("datatype")
            or not item.get("suffix")
        ):
            raise ValueError(f"Config description #{index} is incomplete.")
        rules.append(
            Rule(
                str(item.get("id") or f"rule-{index}"),
                str(item["datatype"]),
                str(item["suffix"]),
                criteria,
            )
        )
    return rules


def volume_root(path: Path | None) -> Path | None:
    if path is None or not path.is_absolute():
        return None
    if len(path.parts) < 3 or path.parts[1] != "Volumes":
        return None
    return Path("/Volumes") / path.parts[2]


def series_number(value: object) -> int | None:
    try:
        return int(str(value).strip()) if value is not None else None
    except (TypeError, ValueError):
        return None


def inspect_zip(path: Path) -> Series:
    from pydicom import dcmread
    from pydicom.errors import InvalidDicomError

    prefix = ARCHIVE_NUMBER_RE.match(path.name)
    order = int(prefix.group(1)) if prefix else None
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            if member.is_dir() or not member.file_size:
                continue
            try:
                with archive.open(member) as dicom_file:
                    dataset = dcmread(
                        dicom_file,
                        force=True,
                        stop_before_pixels=True,
                        specific_tags=["SeriesNumber", "SeriesDescription"],
                    )
            except (InvalidDicomError, EOFError, OSError, ValueError):
                continue
            return Series(
                path,
                order,
                series_number(getattr(dataset, "SeriesNumber", None)),
                str(getattr(dataset, "SeriesDescription", "") or "").strip(),
            )
    raise ValueError("ZIP contains no readable DICOM.")


def inventory_zips(folder: Path) -> list[Series]:
    inventory = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.suffix.casefold() != ".zip":
            continue
        prefix = ARCHIVE_NUMBER_RE.match(path.name)
        order = int(prefix.group(1)) if prefix else None
        if path.is_symlink():
            inventory.append(Series(path, order, None, "", "ZIP symlink skipped."))
            continue
        try:
            inventory.append(inspect_zip(path))
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            inventory.append(Series(path, order, None, "", str(error)))
    return inventory


def matches(actual: object, criterion: object) -> bool:
    if actual is None:
        return False
    if isinstance(criterion, dict):
        options = criterion.get("any")
        return isinstance(options, list) and any(
            matches(actual, option) for option in options
        )
    if isinstance(actual, list):
        return any(matches(value, criterion) for value in actual)
    return fnmatch.fnmatchcase(str(actual), str(criterion))


def rules_for_description(description: str, rules: list[Rule]) -> list[Rule]:
    return [
        rule for rule in rules
        if matches(description, rule.criteria["SeriesDescription"])
    ]


def nifti_stem(path: Path) -> str:
    return path.name[:-7] if path.name.casefold().endswith(".nii.gz") else path.stem


def read_bids_images(session: Path) -> tuple[list[BidsImage], list[str]]:
    if session.is_symlink():
        return [], [f"BIDS session is a symlink: {session}"]
    if not session.is_dir():
        return [], [f"BIDS session does not exist: {session}"]

    images = []
    warnings = []
    for path in sorted(session.rglob("*")):
        if not path.is_file() or not path.name.casefold().endswith((".nii", ".nii.gz")):
            continue
        if path.is_symlink():
            warnings.append(f"NIfTI symlink skipped: {path}")
            continue
        if path.stat().st_size == 0:
            warnings.append(f"Empty NIfTI skipped: {path}")
            continue

        sidecar = path.with_name(f"{nifti_stem(path)}.json")
        if not sidecar.is_file() or sidecar.is_symlink():
            images.append(BidsImage(path, None))
            warnings.append(f"Missing or symlinked sidecar: {sidecar}")
            continue
        try:
            metadata = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            images.append(BidsImage(path, None))
            warnings.append(f"Could not read {sidecar}: {error}")
            continue
        images.append(
            BidsImage(path, metadata if isinstance(metadata, dict) else None)
        )
        if not isinstance(metadata, dict):
            warnings.append(f"Sidecar is not a JSON object: {sidecar}")
    return images, warnings


def bids_modalities(
    images: list[BidsImage], has_probe_pfiles: bool
) -> tuple[str, ...]:
    found = {destination_label(image.path) for image in images}
    if has_probe_pfiles:
        found.add(PROBE_LABEL)
    return tuple(sorted(found, key=label_sort_key))


def is_probe_archive(series: Series) -> bool:
    return "probe" in series.archive.name.casefold()


def is_screen_save_archive(series: Series) -> bool:
    filename = series.archive.name.casefold().replace("_", " ")
    return "screen save" in filename


def is_screen_save(series: Series) -> bool:
    return "screen save" in series.description.casefold() or is_screen_save_archive(series)


def is_stacked_screen_save(series: Series) -> bool:
    filename = series.archive.name.casefold().replace("_", " ")
    description = series.description.casefold().replace("_", " ")
    return "stacked screen save" in filename or "stacked screen save" in description


def is_localizer(series: Series) -> bool:
    return (
        series.number == LOCALIZER_NUMBER
        or series.archive_order == LOCALIZER_NUMBER
    )


def is_excluded_screen_save(series: Series) -> bool:
    return is_screen_save(series) and (
        is_localizer(series) or is_stacked_screen_save(series)
    )


def is_excluded_screen_save_archive(series: Series) -> bool:
    return is_screen_save_archive(series) and (
        is_localizer(series) or is_stacked_screen_save(series)
    )


def count_mrs_files(session: Path, suffix: str) -> int:
    mrs = session / "mrs"
    if mrs.is_symlink() or not mrs.is_dir():
        return 0
    return sum(
        1
        for path in mrs.iterdir()
        if path.is_file()
        and not path.is_symlink()
        and path.stat().st_size > 0
        and path.name.casefold().endswith(suffix)
    )


def count_status(source_count: int, destination_count: int) -> str:
    if source_count == 0:
        return "UNEXPECTED_OUTPUT" if destination_count else "NOT_EXPECTED"
    if source_count == destination_count:
        return "PRESENT"
    return "COUNT_MISMATCH"


def modalities_for(series: Series) -> tuple[str, ...]:
    """Return the raw modality labels for one ZIP, using the converter's name rules.

    Screen Save uses the per-archive rule here (not localizer, not stacked, and
    not excluded 20002), so the count matches the screen-save check below.
    """
    found = set()
    if is_probe_archive(series):
        found.add(PROBE_LABEL)
    if is_screen_save_archive(series):
        if not is_localizer(series) and not is_excluded_screen_save(series):
            found.add(SCREEN_SAVE_LABEL)
    else:
        label = raw_label_from_stem(series.archive.stem)
        if label:
            found.add(label)
    return tuple(sorted(found, key=label_sort_key))


def text_list(values: set[str] | tuple[str, ...] | list[str]) -> str:
    return ";".join(sorted(values, key=label_sort_key))


def new_row(job: Job, status: str) -> dict[str, object]:
    return {
        "timestamp_utc": "",
        "mapping_row": job.row,
        "subject": job.subject,
        "session": job.session,
        "source_archive": "",
        "archive_order": "",
        "series_number": "",
        "series_description": "",
        "series_modalities": "",
        "raw_modalities": "",
        "destination_modalities": "",
        "raw_modalities_missing_from_destination": "",
        "missing_explained_by_conversion_log": "",
        "config_rule_ids": "",
        "matched_config_rule_ids": "",
        "missing_config_rule_ids": "",
        "destination_files": "",
        "probe_source_count": "",
        "probe_svs_pfile_count": "",
        "probe_status": "",
        "screen_save_source_count": "",
        "screen_save_nifti_count": "",
        "screen_save_status": "",
        "status": status,
        "notes": "",
    }


def rule_matches_image(rule: Rule, image: BidsImage, session: Path) -> bool:
    if not rule_matches_metadata(rule, image):
        return False
    try:
        relative = image.path.relative_to(session)
    except ValueError:
        return False
    suffix = nifti_stem(image.path).rsplit("_", 1)[-1]
    return (
        bool(relative.parts)
        and relative.parts[0] == rule.datatype
        and suffix.casefold() == rule.suffix.casefold()
    )


def rule_matches_metadata(rule: Rule, image: BidsImage) -> bool:
    metadata = image.metadata
    return metadata is not None and all(
        key in metadata and matches(metadata[key], expected)
        for key, expected in rule.criteria.items()
    )


def is_logged_incomplete(series: Series, log_row: dict[str, str]) -> bool:
    """True when the conversion log marks this series or its modality as incomplete.

    Matches a suspected series number from images_suspected_incomplete, or a
    "<modality> image incomplete" note (Bryce_followup) for one of its labels.
    """
    if not log_row:
        return False
    number = archive_series_number(series.archive.stem)
    if number is not None and number in suspected_series_numbers(log_row):
        return True
    keys = {modality_key(label) for label in modalities_for(series)}
    return bool(keys & acknowledged_for_row(log_row))


def audit_series(
    job: Job,
    series: Series,
    session: Path,
    rules: list[Rule],
    images: list[BidsImage],
    raw: str,
    destination: str,
    missing_modalities: str,
    explained_missing: str,
    log_row: dict[str, str],
    warnings: list[str],
    probe_audit: CountAudit,
    screen_save_audit: CountAudit,
) -> dict[str, object]:
    row = new_row(job, "NOT_CONFIGURED")
    row.update(
        source_archive=series.archive,
        archive_order=(
            series.archive_order if series.archive_order is not None else ""
        ),
        series_number=series.number if series.number is not None else "",
        series_description=series.description,
        raw_modalities=raw,
        destination_modalities=destination,
        raw_modalities_missing_from_destination=missing_modalities,
        missing_explained_by_conversion_log=explained_missing,
        probe_source_count=probe_audit.source_count,
        probe_svs_pfile_count=probe_audit.destination_count,
        probe_status=probe_audit.status,
        screen_save_source_count=screen_save_audit.source_count,
        screen_save_nifti_count=screen_save_audit.destination_count,
        screen_save_status=screen_save_audit.status,
    )
    if is_excluded_screen_save(series):
        note = (
            "Stacked Screen Save is excluded."
            if is_stacked_screen_save(series)
            else "Unwanted Screen Save 20002 is excluded."
        )
        row.update(status="EXCLUDED_SCREEN_SAVE", notes=note)
        row["series_modalities"] = ""
        return row
    if series.error:
        row.update(status="DICOM_READ_ERROR", notes=series.error)
        return row

    candidates = rules_for_description(series.description, rules)
    series_labels = modalities_for(series)
    row["series_modalities"] = ";".join(series_labels)
    if PROBE_LABEL in series_labels:
        row.update(
            status=f"PROBE_{probe_audit.status}",
            notes=(
                f"PROBE ZIPs: {probe_audit.source_count}; "
                f"_svs.7 files in mrs: {probe_audit.destination_count}."
            ),
        )
        return row
    if SCREEN_SAVE_LABEL in series_labels:
        row.update(
            status=f"SCREEN_SAVE_{screen_save_audit.status}",
            notes=(
                f"Screen Save ZIPs (excluding 20002): "
                f"{screen_save_audit.source_count}; screen-save NIfTIs in mrs: "
                f"{screen_save_audit.destination_count}."
            ),
        )
        return row
    if not candidates:
        return row

    by_number = [
        image for image in images
        if image.metadata is not None
        and series_number(image.metadata.get("SeriesNumber")) == series.number
    ] if series.number is not None else []
    by_description = [
        image for image in by_number
        if image.metadata is not None
        and str(image.metadata.get("SeriesDescription", "")).casefold()
        == series.description.casefold()
    ]
    output_images = by_description or by_number
    matched = [
        rule for rule in candidates
        if any(rule_matches_image(rule, image, session) for image in by_number)
    ]
    misplaced = [
        rule for rule in candidates
        if any(rule_matches_metadata(rule, image) for image in by_number)
        and rule not in matched
    ]
    missing = [rule for rule in candidates if rule not in matched]
    if not missing:
        status = "PRESENT"
    elif matched:
        status = "PARTIAL_CANDIDATES"
    elif misplaced:
        status = "PRESENT_WRONG_LOCATION"
    elif output_images:
        status = "PRESENT_CRITERIA_MISMATCH"
    elif is_logged_incomplete(series, log_row):
        status = "SUSPECTED_PARTIAL_IN_LOG"
    else:
        status = "MISSING_CANDIDATE"

    row.update(
        status=status,
        config_rule_ids=";".join(rule.rule_id for rule in candidates),
        matched_config_rule_ids=";".join(rule.rule_id for rule in matched),
        missing_config_rule_ids=";".join(rule.rule_id for rule in missing),
        destination_files=";".join(
            str(image.path.relative_to(session)) for image in output_images
        ),
    )
    notes = []
    if series.archive_order is not None and series.number is not None:
        if series.archive_order != series.number:
            notes.append(
                f"ZIP order {series.archive_order} differs from "
                f"SeriesNumber {series.number}."
            )
    if status == "MISSING_CANDIDATE":
        notes.append("No matching BIDS NIfTI/JSON output was found.")
    if status == "SUSPECTED_PARTIAL_IN_LOG":
        notes.append(
            "No matching BIDS output, but the conversion log lists this series or "
            "modality as incomplete (images_suspected_incomplete or Bryce_followup). "
            "Likely partial source data, not a missing image."
        )
    if status == "PRESENT_CRITERIA_MISMATCH":
        notes.append("A BIDS image exists, but its sidecar does not meet the config criteria.")
    if status == "PRESENT_WRONG_LOCATION":
        notes.append("Matching sidecar found outside the configured datatype/suffix.")
    if status == "PARTIAL_CANDIDATES":
        notes.append("Only some description-matching config rules have outputs.")
    unresolved = [
        f"{rule.rule_id}:{key}={value}"
        for rule in missing
        for key, value in rule.criteria.items()
        if key != "SeriesDescription"
    ]
    if unresolved:
        notes.append(
            "Description matches are candidates; raw DICOM could not verify "
            "extra criteria: " + "; ".join(unresolved)
        )
    if not output_images and warnings:
        notes.append(f"{len(warnings)} BIDS image/sidecar warning(s).")
    if series.number is None:
        notes.append("SeriesNumber unavailable; output matching is not possible.")
    row["notes"] = " ".join(notes)
    return row


def audit_job(
    job: Job, rules: list[Rule], log_row: dict[str, str]
) -> list[dict[str, object]]:
    if job.ignored:
        return []
    if (
        not SUBJECT_RE.fullmatch(job.subject)
        or not SESSION_RE.fullmatch(job.session)
        or job.source_directory is None
        or volume_root(job.source_directory) is None
        or not job.original_folder
        or "/" in job.original_folder
        or "\\" in job.original_folder
        or job.original_folder in {".", ".."}
    ):
        return [new_row(job, "INVALID_MAPPING")]

    source = job.source_directory / job.original_folder
    session = BIDS_ROOT / job.subject / job.session
    images, warnings = read_bids_images(session)
    if source.is_symlink():
        return [new_row(job, "SOURCE_SYMLINK")]
    probe_pfile_count = count_mrs_files(session, "_svs.7")
    destination_labels = bids_modalities(images, probe_pfile_count > 0)
    destination = text_list(destination_labels)
    if not source.is_dir():
        row = new_row(job, "SOURCE_NOT_FOUND")
        row["destination_modalities"] = destination
        row["notes"] = f"DICOM source folder not found: {source}"
        return [row]

    inventory = inventory_zips(source)
    probe_source_count = sum(is_probe_archive(item) for item in inventory)
    screen_save_source_count = sum(
        is_screen_save_archive(item) and not is_excluded_screen_save_archive(item)
        for item in inventory
    )
    screen_save_nifti_count = count_mrs_files(
        session, "_screensave.nii.gz"
    )
    probe_audit = CountAudit(
        probe_source_count,
        probe_pfile_count,
        count_status(probe_source_count, probe_pfile_count),
    )
    screen_save_audit = CountAudit(
        screen_save_source_count,
        screen_save_nifti_count,
        count_status(screen_save_source_count, screen_save_nifti_count),
    )
    if not inventory:
        row = new_row(job, "NO_ZIP_ARCHIVES")
        row["destination_modalities"] = destination
        row.update(
            probe_source_count=probe_audit.source_count,
            probe_svs_pfile_count=probe_audit.destination_count,
            probe_status=probe_audit.status,
            screen_save_source_count=screen_save_audit.source_count,
            screen_save_nifti_count=screen_save_audit.destination_count,
            screen_save_status=screen_save_audit.status,
        )
        row["notes"] = "No ZIP archives found."
        return [row]

    raw_labels = set()
    for item in inventory:
        raw_labels.update(modalities_for(item))
    raw = text_list(raw_labels)
    missing = raw_labels - set(destination_labels)
    missing_modalities = text_list(missing)
    explained = acknowledged_for_row(log_row)
    explained_missing = text_list(
        label for label in missing if modality_key(label) in explained
    )
    return [
        audit_series(
            job,
            item,
            session,
            rules,
            images,
            raw,
            destination,
            missing_modalities,
            explained_missing,
            log_row,
            warnings,
            probe_audit,
            screen_save_audit,
        )
        for item in inventory
    ]


def write_report(rows: list[dict[str, object]]) -> None:
    try:
        openpyxl = importlib.import_module("openpyxl")
    except ImportError as error:
        raise RuntimeError(
            "openpyxl is required to write the Excel audit report."
        ) from error

    timestamp = datetime.now(timezone.utc).isoformat()
    workbook = openpyxl.Workbook()
    conversion_sheet = workbook.active
    if conversion_sheet is None:
        raise RuntimeError("Could not create the Conversion Audit worksheet.")
    conversion_sheet.title = "Conversion Audit"
    excluded_sheet = workbook.create_sheet("Excluded Images")
    for sheet in (conversion_sheet, excluded_sheet):
        sheet.append(REPORT_COLUMNS)
        sheet.freeze_panes = "A2"

    excluded_statuses = {
        "EXCLUDED_LOCALIZER",
        "EXCLUDED_SCREEN_SAVE",
        "NOT_CONFIGURED",
    }
    first_session_row: dict[tuple[str, str], int] = {}
    first_conversion_row: dict[tuple[str, str], int] = {}
    for index, row in enumerate(rows):
        session_key = (str(row.get("subject", "")), str(row.get("session", "")))
        if not all(session_key):
            continue
        first_session_row.setdefault(session_key, index)
        if row.get("status") not in excluded_statuses:
            first_conversion_row.setdefault(session_key, index)

    summary_owner = {
        session_key: first_conversion_row.get(session_key, first_index)
        for session_key, first_index in first_session_row.items()
    }
    for index, row in enumerate(rows):
        output = dict(row)
        session_key = (
            str(output.get("subject", "")),
            str(output.get("session", "")),
        )
        if all(session_key) and summary_owner.get(session_key) != index:
            for column in SESSION_SUMMARY_COLUMNS:
                output[column] = ""
        output["timestamp_utc"] = timestamp
        sheet = (
            excluded_sheet
            if output.get("status") in excluded_statuses
            else conversion_sheet
        )
        sheet.append(
            [
                str(value) if isinstance(value, Path) else value
                for value in (output.get(column, "") for column in REPORT_COLUMNS)
            ]
        )
    for sheet in (conversion_sheet, excluded_sheet):
        sheet.auto_filter.ref = sheet.dimensions
    workbook.save(REPORT_FILE)


def main() -> int:
    parse_arguments()
    try:
        for path in (MAPPING_CSV, CONFIG_FILE):
            if not path.is_file():
                raise FileNotFoundError(f"Required file not found: {path}")
        if not BIDS_ROOT.is_dir():
            raise FileNotFoundError(f"BIDS destination not found: {BIDS_ROOT}")
        jobs = read_jobs(MAPPING_CSV)
        rules = read_rules(CONFIG_FILE)
        if importlib.util.find_spec("pydicom") is None:
            raise RuntimeError("pydicom is required to inspect DICOM ZIPs.")

        volumes = {Path("/Volumes/BIDS")}
        for job in jobs:
            if job.ignored:
                continue
            root = volume_root(job.source_directory)
            if root is not None:
                volumes.add(root)
        if report_unavailable_volumes(sorted(volumes)):
            return 1

        _, log_rows = read_conversion_log()
        rows = []
        jobs_to_audit = [job for job in jobs if not job.ignored]
        for index, job in enumerate(jobs_to_audit, start=1):
            print(f"[{index}/{len(jobs_to_audit)}] {job.subject}/{job.session}")
            log_row = log_rows.get((job.subject, job.session), {})
            try:
                rows.extend(audit_job(job, rules, log_row))
            except (OSError, ValueError, zipfile.BadZipFile) as error:
                row = new_row(job, "AUDIT_ERROR")
                row["notes"] = str(error)
                rows.append(row)
        write_report(rows)
    except (OSError, ValueError, RuntimeError, csv.Error) as error:
        print(f"Audit stopped: {error}", file=sys.stderr)
        return 1

    counts = {}
    for row in rows:
        status = str(row["status"])
        counts[status] = counts.get(status, 0) + 1
    unresolved = sum(
        counts.get(status, 0)
        for status in (
            "MISSING_CANDIDATE",
            "PARTIAL_CANDIDATES",
            "PRESENT_CRITERIA_MISMATCH",
            "PRESENT_WRONG_LOCATION",
            "PROBE_COUNT_MISMATCH",
            "PROBE_UNEXPECTED_OUTPUT",
            "SCREEN_SAVE_COUNT_MISMATCH",
            "SCREEN_SAVE_UNEXPECTED_OUTPUT",
        )
    )
    print(f"\nReport overwritten: {REPORT_FILE}")
    print(f"Series inventory rows: {len(rows)}")
    for status, count in sorted(counts.items()):
        print(f"  {status}: {count}")
    print(f"Missing or unresolved candidates: {unresolved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
