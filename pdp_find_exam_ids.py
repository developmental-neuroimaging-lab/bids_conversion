#!/usr/bin/env python3
"""Find PDP ExamIDs in the SFMRRC Datasets PACS copy and record unique matches.

The mapping CSV links each study-code folder name to its BIDS subject/session.
This script searches the separate Datasets volume for the equivalent folder,
whose name contains the same date and study-code information and ends in a
five-digit ExamID. By default, both PDP and BEAM Datasets directories are
searched.

The scan date must match. A folder may then match by participant ID, study
code, or both. Exact matches are preferred, followed by matches containing
both identifiers, then matches containing only one. Ties at the best level are
reported for review. Matching ignores the date's position and separators. For
example:

    Mapping CSV:  383-A-PDCP20_004-20200830
    Datasets:     20200830-383-A-PDCP20_004-12899
    ExamID:       12899

The script reads and updates fields by CSV header, not by column position. By
default it previews the results and appends a report to the log beside the
mapping CSV without changing the mapping. Use --apply to fill blank ExamID
cells for unique matches. Existing ExamIDs are preserved; disagreements are
reported for manual review. Before updating, the script creates a timestamped
backup of the mapping CSV.

The /Volumes/BIDS and /Volumes/Datasets network volumes must be mounted. If
either is unavailable, the script names it and exits before looking up or
writing data.

Examples:
    python3 pdp_find_exam_ids.py
    python3 pdp_find_exam_ids.py --apply
    python3 pdp_find_exam_ids.py --mapping-csv /path/to/mapping.csv

All mapping rows with an Original Folder Name are checked, including rows
marked dcm2bids-ignore. Ambiguous matches, missing source folders, malformed
names, and existing ExamID disagreements are logged without changing those
cells.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from volume_checks import report_unavailable_volumes


DEFAULT_MAPPING_CSV = Path(
    "/Volumes/BIDS/CL_PDP_2026-reconvert/sourcedata/"
    "PDP_study-code_sub-ses_mapping_20261126.csv"
)
DEFAULT_DATASET_ROOTS = (
    Path("/Volumes/Datasets/CL_ACH_PDC19P"),
    Path("/Volumes/Datasets/CL_ACH_BEAM"),
)
LOG_PATH = "/Volumes/BIDS/CL_PDP_2026-reconvert/code/"
LOG_FILENAME = "PDP_exam_id_lookup_log.csv"

REQUIRED_COLUMNS = {
    "ExamID",
    "Original Folder Name",
    "Subject Folder",
    "Sorted Folder Name",
}
DATE_PATTERN = re.compile(r"(?<!\d)(\d{8})(?!\d)")
EXAM_ID_SUFFIX_PATTERN = re.compile(r"(\d{5})$")
IDENTIFIER_PATTERNS = (
    re.compile(
        r"(?i)(?:PDCP|PDC|PCDP)(?:[-_]?(?:\d{2,4}[-_]\d{3}|[-_]\d{3}))"
    ),
    re.compile(r"(?i)BM[-_][A-Z][-_]\d{3}"),
    re.compile(r"(?i)BM\d{2}[-_]\d{3}"),
)
IDENTIFIER_TOKEN_PATTERN = re.compile(r"[A-Za-z]+|\d+")
LOG_COLUMNS = (
    "timestamp_utc",
    "mapping_row",
    "subject",
    "session",
    "original_folder_name",
    "status",
    "identified_exam_id",
    "existing_exam_id",
    "matching_dataset_folders",
    "message",
)


@dataclass(frozen=True)
class MappingRow:
    """A mapping CSV row with the fields needed for ExamID lookup."""

    row_number: int
    original_folder_name: str
    subject: str
    session: str
    exam_id: str


@dataclass(frozen=True)
class LookupResult:
    """The lookup outcome for one mapping row."""

    row: MappingRow
    status: str
    identified_exam_id: str = ""
    matching_folders: tuple[str, ...] = ()
    message: str = ""


@dataclass(frozen=True)
class CandidateMatch:
    """A dataset folder match and the strength of its identifying evidence."""

    path: Path
    basis: str
    score: int


def parse_arguments() -> argparse.Namespace:
    """Parse command-line options."""
    parser = argparse.ArgumentParser(
        description=(
            "Look up ExamIDs by matching mapping CSV folder names against "
            "the separate Datasets volume."
        ),
        epilog=(
            "Examples:\n"
            "  python3 pdp_find_exam_ids.py\n"
            "  python3 pdp_find_exam_ids.py --apply"
        ),
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--mapping-csv",
        type=Path,
        default=DEFAULT_MAPPING_CSV,
        help=f"mapping CSV path (default: {DEFAULT_MAPPING_CSV})",
    )
    parser.add_argument(
        "--dataset-root",
        type=Path,
        action="append",
        metavar="PATH",
        help=(
            "directory containing ExamID-named datasets; may be repeated "
            "(default: search both configured Datasets directories)"
        ),
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="fill blank ExamID cells for unique matches; default is preview only",
    )
    return parser.parse_args()


def normalize_name(value: str) -> str:
    """Remove punctuation and case differences from a folder-name fragment."""
    return re.sub(r"[^A-Za-z0-9]", "", value).casefold()


def parse_mapping_name(folder_name: str) -> tuple[str, str] | None:
    """Return the one date and normalized non-date name from a mapping folder."""
    dates = DATE_PATTERN.findall(folder_name)
    if len(dates) != 1:
        return None

    name_without_date = DATE_PATTERN.sub("", folder_name, count=1)
    normalized_name = normalize_name(name_without_date)
    if not normalized_name:
        return None
    return dates[0], normalized_name


def identifier_tokens(value: str) -> tuple[str, ...]:
    """Split an identifier into comparable letter and number tokens."""
    return tuple(
        token.casefold() for token in IDENTIFIER_TOKEN_PATTERN.findall(value)
    )


def contains_token_sequence(
    candidate_tokens: tuple[str, ...], identifier: tuple[str, ...]
) -> bool:
    """Check for an exact, contiguous identifier token sequence."""
    if not identifier or len(identifier) > len(candidate_tokens):
        return False
    return any(
        candidate_tokens[index : index + len(identifier)] == identifier
        for index in range(len(candidate_tokens) - len(identifier) + 1)
    )


def extract_identifiers(
    folder_name: str,
) -> tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]:
    """Return the participant ID and study-code token sequences in a name."""
    name_without_date = DATE_PATTERN.sub("", folder_name, count=1)
    code_matches = sorted(
        (
            match
            for pattern in IDENTIFIER_PATTERNS
            for match in pattern.finditer(name_without_date)
        ),
        key=lambda match: match.start(),
    )
    study_codes = tuple(
        dict.fromkeys(identifier_tokens(match.group()) for match in code_matches)
    )

    participant_id: tuple[str, ...] = ()
    if code_matches:
        participant_prefix = name_without_date[: code_matches[0].start()]
        candidate_id = identifier_tokens(participant_prefix)
        if any(token.isdigit() for token in candidate_id):
            participant_id = candidate_id

    return participant_id, study_codes


def matching_basis(
    mapping_folder_name: str, dataset_folder_name: str
) -> tuple[str, int] | None:
    """Return the strongest date-and-identifier match between two folder names."""
    mapping_name = parse_mapping_name(mapping_folder_name)
    dataset_dates = DATE_PATTERN.findall(dataset_folder_name)
    if mapping_name is None or len(dataset_dates) != 1:
        return None

    expected_date, normalized_mapping_name = mapping_name
    if dataset_dates[0] != expected_date:
        return None

    candidate_name = DATE_PATTERN.sub("", dataset_folder_name, count=1)
    if EXAM_ID_SUFFIX_PATTERN.search(dataset_folder_name):
        candidate_name = re.sub(r"[-_ ]?\d{5}$", "", candidate_name)

    if normalize_name(candidate_name) == normalized_mapping_name:
        return "exact original name", 3

    candidate_tokens = identifier_tokens(candidate_name)
    participant_id, study_codes = extract_identifiers(mapping_folder_name)
    participant_matches = contains_token_sequence(candidate_tokens, participant_id)
    study_code_matches = any(
        contains_token_sequence(candidate_tokens, code) for code in study_codes
    )

    if participant_matches and study_code_matches:
        return "participant ID and study code", 2
    if participant_matches:
        return "participant ID", 1
    if study_code_matches:
        return "study code", 1
    return None


def find_candidate_folders(
    folder_name: str, dataset_folders: list[Path]
) -> tuple[list[CandidateMatch], list[CandidateMatch]]:
    """Find date-and-identifier matches with valid/malformed ExamID suffixes."""
    valid_matches: list[CandidateMatch] = []
    malformed_matches: list[CandidateMatch] = []

    for candidate in dataset_folders:
        evidence = matching_basis(folder_name, candidate.name)
        if evidence is None:
            continue

        match = CandidateMatch(candidate, evidence[0], evidence[1])
        if EXAM_ID_SUFFIX_PATTERN.search(candidate.name):
            valid_matches.append(match)
        else:
            malformed_matches.append(match)

    return valid_matches, malformed_matches


def read_mapping_rows(mapping_csv: Path) -> tuple[list[str], list[dict[str, str]], list[MappingRow]]:
    """Load mapping rows by header name, retaining every column for safe rewrite."""
    with mapping_csv.open("r", newline="", encoding="utf-8-sig") as mapping_file:
        reader = csv.DictReader(mapping_file)
        fieldnames = reader.fieldnames or []
        if len(fieldnames) != len(set(fieldnames)):
            raise ValueError("The mapping CSV contains duplicate column headers.")

        missing_columns = REQUIRED_COLUMNS - set(fieldnames)
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(f"Mapping CSV is missing required columns: {missing}")

        rows: list[dict[str, str]] = []
        mapping_rows: list[MappingRow] = []
        for row_number, raw_row in enumerate(reader, start=2):
            if None in raw_row:
                raise ValueError(
                    f"Mapping CSV row {row_number} has more values than its header."
                )
            row = {key: value or "" for key, value in raw_row.items()}
            rows.append(row)
            mapping_rows.append(
                MappingRow(
                    row_number=row_number,
                    original_folder_name=row["Original Folder Name"].strip(),
                    subject=row["Subject Folder"].strip(),
                    session=row["Sorted Folder Name"].strip(),
                    exam_id=row["ExamID"].strip(),
                )
            )

    return fieldnames, rows, mapping_rows


def lookup_exam_id(
    mapping_row: MappingRow,
    dataset_roots: tuple[Path, ...],
    dataset_folders: list[Path],
    unavailable_roots: tuple[str, ...] = (),
) -> LookupResult:
    """Find an ExamID for one mapping row without modifying the CSV."""
    if not mapping_row.original_folder_name:
        return LookupResult(
            mapping_row,
            "invalid_mapping_name",
            message="Original Folder Name is blank.",
        )
    if parse_mapping_name(mapping_row.original_folder_name) is None:
        return LookupResult(
            mapping_row,
            "invalid_mapping_name",
            message="Expected exactly one 8-digit date in Original Folder Name.",
        )

    valid_matches, malformed_matches = find_candidate_folders(
        mapping_row.original_folder_name, dataset_folders
    )
    all_matches = valid_matches + malformed_matches
    matching_paths = tuple(
        f"{match.path} [{match.basis}]" for match in all_matches
    )
    if not all_matches:
        if unavailable_roots:
            return LookupResult(
                mapping_row,
                "dataset_source_unavailable",
                message=(
                    "No match was found in the available roots, and the search "
                    f"is incomplete because these roots were unavailable: "
                    f"{', '.join(unavailable_roots)}."
                ),
            )
        return LookupResult(
            mapping_row,
            "dataset_not_found",
            message=(
                "No matching dataset folder found under: "
                + ", ".join(str(root) for root in dataset_roots)
            ),
        )

    best_score = max(match.score for match in all_matches)
    best_matches = [match for match in all_matches if match.score == best_score]
    if len(best_matches) > 1:
        return LookupResult(
            mapping_row,
            "multiple_matches",
            matching_folders=matching_paths,
            message=(
                "Several dataset folders have the same strongest matching "
                f"evidence ({best_matches[0].basis}); resolve manually."
                + (
                    f" These roots could not be checked: {', '.join(unavailable_roots)}."
                    if unavailable_roots
                    else ""
                )
            ),
        )
    if unavailable_roots:
        identified_exam_id = ""
        if best_matches[0] in valid_matches:
            exam_id_match = EXAM_ID_SUFFIX_PATTERN.search(best_matches[0].path.name)
            if exam_id_match is not None:
                identified_exam_id = exam_id_match.group(1)
        return LookupResult(
            mapping_row,
            "dataset_source_unavailable",
            identified_exam_id=identified_exam_id,
            matching_folders=matching_paths,
            message=(
                "Search is incomplete; could not verify a unique match because "
                f"these roots were unavailable: {', '.join(unavailable_roots)}."
            ),
        )
    matched_folder = best_matches[0]
    if matched_folder in malformed_matches:
        return LookupResult(
            mapping_row,
            "invalid_exam_id_suffix",
            matching_folders=matching_paths,
            message=(
                "Best matching folder does not end in exactly five ExamID digits."
            ),
        )

    exam_id_match = EXAM_ID_SUFFIX_PATTERN.search(matched_folder.path.name)
    if exam_id_match is None:
        return LookupResult(
            mapping_row,
            "invalid_exam_id_suffix",
            matching_folders=matching_paths,
            message="Matching folder does not end in exactly five ExamID digits.",
        )
    identified_exam_id = exam_id_match.group(1)
    match_message = f"Unique best match by {matched_folder.basis}."
    weaker_matches = [match for match in all_matches if match.score < best_score]
    if weaker_matches:
        alternatives = "; ".join(
            f"{match.path} [{match.basis}]" for match in weaker_matches
        )
        match_message += f" Lower-confidence matching folder(s): {alternatives}"

    if mapping_row.exam_id:
        if mapping_row.exam_id == identified_exam_id:
            return LookupResult(
                mapping_row,
                "already_present",
                identified_exam_id=identified_exam_id,
                matching_folders=matching_paths,
                message=(
                    "Existing ExamID agrees with the unique best folder match. "
                    + match_message
                ),
            )
        return LookupResult(
            mapping_row,
            "existing_exam_id_mismatch",
            identified_exam_id=identified_exam_id,
            matching_folders=matching_paths,
            message=(
                f"Existing ExamID {mapping_row.exam_id} differs from the "
                f"identified ExamID {identified_exam_id}; existing value preserved. "
                + match_message
            ),
        )

    return LookupResult(
        mapping_row,
        "unique_match",
        identified_exam_id=identified_exam_id,
        matching_folders=matching_paths,
        message=match_message,
    )


def load_dataset_folders(
    dataset_roots: tuple[Path, ...],
) -> tuple[list[Path], tuple[str, ...]]:
    """List dataset folders and report any unavailable search roots."""
    dataset_folders: list[Path] = []
    unavailable_roots: list[str] = []

    for root in dataset_roots:
        if not root.is_dir():
            unavailable_roots.append(f"{root} (not available)")
            continue
        try:
            dataset_folders.extend(
                sorted(path for path in root.iterdir() if path.is_dir())
            )
        except OSError as error:
            unavailable_roots.append(f"{root} ({error})")

    return dataset_folders, tuple(unavailable_roots)


def append_log(log_path: Path, results: list[LookupResult]) -> None:
    """Append this run's lookup outcomes to the persistent CSV log."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_exists = log_path.exists() and log_path.stat().st_size > 0
    needs_separator = False
    if log_exists:
        with log_path.open("rb") as existing_log:
            existing_log.seek(-1, 2)
            needs_separator = existing_log.read(1) not in {b"\n", b"\r"}

    with log_path.open("a", newline="", encoding="utf-8") as log_file:
        if needs_separator:
            log_file.write("\n")
        writer = csv.DictWriter(log_file, fieldnames=LOG_COLUMNS)
        if not log_exists:
            writer.writeheader()
        timestamp = datetime.now(timezone.utc).isoformat()
        for result in results:
            row = result.row
            writer.writerow(
                {
                    "timestamp_utc": timestamp,
                    "mapping_row": row.row_number,
                    "subject": row.subject,
                    "session": row.session,
                    "original_folder_name": row.original_folder_name,
                    "status": result.status,
                    "identified_exam_id": result.identified_exam_id,
                    "existing_exam_id": row.exam_id,
                    "matching_dataset_folders": ";".join(result.matching_folders),
                    "message": result.message,
                }
            )


def write_mapping_updates(
    mapping_csv: Path,
    fieldnames: list[str],
    rows: list[dict[str, str]],
    results: list[LookupResult],
) -> Path | None:
    """Back up and atomically write unique ExamID matches into blank cells."""
    updated_row_numbers = {
        result.row.row_number
        for result in results
        if result.status == "unique_match"
    }
    if not updated_row_numbers:
        return None

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_path = mapping_csv.with_name(
        f"{mapping_csv.name}.{timestamp}.bak"
    )
    shutil.copy2(mapping_csv, backup_path)

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8-sig",
            dir=mapping_csv.parent,
            prefix=f".{mapping_csv.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            writer = csv.DictWriter(temporary_file, fieldnames=fieldnames)
            writer.writeheader()
            for row_number, row in enumerate(rows, start=2):
                if row_number in updated_row_numbers:
                    result = next(
                        result
                        for result in results
                        if result.row.row_number == row_number
                    )
                    row["ExamID"] = result.identified_exam_id
                writer.writerow(row)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        original_mode = stat.S_IMODE(mapping_csv.stat().st_mode)
        os.chmod(temporary_path, original_mode)
        os.replace(temporary_path, mapping_csv)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    return backup_path


def summarize(results: list[LookupResult]) -> None:
    """Print counts and per-row outcomes for the lookup run."""
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
        print(
            f"Row {result.row.row_number}: {result.row.subject}/"
            f"{result.row.session} | {result.status} | "
            f"{result.row.original_folder_name}"
        )
        if result.matching_folders:
            print(f"  Matching folder(s): {', '.join(result.matching_folders)}")
        if result.message:
            print(f"  {result.message}")

    print("\nLookup summary:")
    for status, count in sorted(counts.items()):
        print(f"  {status}: {count}")


def main() -> int:
    """Run the ExamID lookup and optionally update the mapping CSV."""
    arguments = parse_arguments()
    mapping_csv = arguments.mapping_csv
    dataset_roots = tuple(arguments.dataset_root or DEFAULT_DATASET_ROOTS)
    log_path = Path(LOG_PATH) / LOG_FILENAME

    try:
        if report_unavailable_volumes(
            (Path("/Volumes/BIDS"), Path("/Volumes/Datasets"))
        ):
            return 1

        if not mapping_csv.is_file():
            raise FileNotFoundError(f"Mapping CSV not found: {mapping_csv}")

        fieldnames, rows, mapping_rows = read_mapping_rows(mapping_csv)
        dataset_folders, unavailable_roots = load_dataset_folders(dataset_roots)
        results = [
            lookup_exam_id(
                row,
                dataset_roots,
                dataset_folders,
                unavailable_roots,
            )
            for row in mapping_rows
        ]

        for root in unavailable_roots:
            print(f"Dataset search root unavailable: {root}", file=sys.stderr)
        summarize(results)
        append_log(log_path, results)
        print(f"\nLookup log appended to: {log_path}")

        if arguments.apply:
            backup_path = write_mapping_updates(
                mapping_csv, fieldnames, rows, results
            )
            if backup_path is None:
                print("No blank ExamID cells had a unique match; mapping CSV unchanged.")
            else:
                print(f"Mapping CSV updated. Original backed up to: {backup_path}")
        else:
            unique_matches = sum(result.status == "unique_match" for result in results)
            print(
                f"Preview only: {unique_matches} blank ExamID cell(s) can be filled. "
                "Re-run with --apply to update the mapping CSV."
            )
    except (OSError, ValueError, csv.Error) as error:
        print(f"ExamID lookup failed: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
