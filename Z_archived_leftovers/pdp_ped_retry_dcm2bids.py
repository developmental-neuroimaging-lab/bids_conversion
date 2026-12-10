#!/usr/bin/env python3
"""One-off: rerun dcm2bids for exams whose MISSING_CANDIDATE rows flag PhaseEncodingDirection=j-.

Each exam is staged locally, its ZIP archives are extracted with the workflow's
helper, and dcm2bids runs once per exam (matching pdp_bids_conversion.py). All
outputs, including the dcm2bids logs, go under PED_OUTPUT_ROOT. The BIDS
destination is never written.

Requires the system python3 (openpyxl) and the repo's pdp_bids_conversion module.
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import subprocess
import sys
import tempfile
from collections import OrderedDict
from pathlib import Path

import openpyxl

REPO_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT))
import pdp_bids_conversion as workflow  # noqa: E402

AUDIT_XLSX = Path("/Volumes/BIDS/CL_PDP_2026-reconvert/code/bids_pdp-reconvert_2026_audit.xlsx")
PED_OUTPUT_ROOT = Path("/Users/bryce/Desktop/Projects/BIDS_workspace/PED_outputs")
DCM2BIDS = Path("/Users/bryce/Desktop/Code/venvs/neuroimaging-tools/bin/dcm2bids")
FLAG = "PhaseEncodingDirection=j-"
ACQ_PATTERN = re.compile(r"_(acq-[A-Za-z0-9]+)_")


def load_flagged_exams(audit_path: Path) -> OrderedDict:
    """Group flagged MISSING_CANDIDATE rows by (exam folder, subject, session)."""
    workbook = openpyxl.load_workbook(audit_path, read_only=True)
    sheet = workbook["Conversion Audit"]
    rows = sheet.iter_rows(values_only=True)
    header = next(rows)
    column = {name: index for index, name in enumerate(header)}

    exams: OrderedDict = OrderedDict()
    for row in rows:
        if not row or row[column["status"]] != "MISSING_CANDIDATE":
            continue
        if FLAG not in (row[column["notes"]] or ""):
            continue
        exam_dir = Path(row[column["source_archive"]]).parent
        key = (exam_dir, row[column["subject"]], row[column["session"]])
        exams.setdefault(key, []).append(str(row[column["series_number"]]))
    return exams


def run_exam(exam_dir: Path, subject: str, session: str, output_root: Path) -> dict:
    """Stage one exam, extract its archives, and run dcm2bids into its own output folder."""
    job_name = f"{subject}_{session}_{exam_dir.name}"
    job_output = output_root / job_name
    if job_output.exists():
        shutil.rmtree(job_output)
    job_output.mkdir(parents=True)

    result = {
        "exam_folder": exam_dir.name,
        "subject": subject,
        "session": session,
        "dcm2bids_exit_code": "",
        "nifti_count": 0,
        "acquisitions_produced": "",
        "output_folder": str(job_output),
        "error": "",
    }
    if not exam_dir.is_dir():
        result["error"] = f"Source folder not found: {exam_dir}"
        return result

    try:
        workflow.LOCAL_WORKSPACE.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=f"ped-{subject}-{session}-", dir=workflow.LOCAL_WORKSPACE
        ) as temporary_directory:
            staged_source = Path(temporary_directory) / "sourcedata" / exam_dir.name
            staged_source.parent.mkdir(parents=True)
            shutil.copytree(exam_dir, staged_source, copy_function=shutil.copy2)
            workflow.extract_all_archives(staged_source)

            command = [
                str(DCM2BIDS),
                "-d", str(staged_source),
                "-p", subject,
                "-s", session,
                "-c", str(workflow.DCM2BIDS_CONFIG),
                "-o", str(job_output),
            ]
            completed = subprocess.run(command, check=False)
            result["dcm2bids_exit_code"] = completed.returncode
    except (OSError, ValueError, RuntimeError) as error:
        result["error"] = f"{type(error).__name__}: {error}"

    niftis = sorted(job_output.rglob("*.nii*"))
    result["nifti_count"] = len(niftis)
    acquisitions = sorted({m.group(1) for path in niftis for m in ACQ_PATTERN.finditer(path.name)})
    result["acquisitions_produced"] = ";".join(acquisitions)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--audit", type=Path, default=AUDIT_XLSX)
    parser.add_argument("--out", type=Path, default=PED_OUTPUT_ROOT)
    parser.add_argument("--limit", type=int, default=None, help="Only run the first N exams.")
    parser.add_argument("--dry-run", action="store_true", help="List flagged exams and exit.")
    args = parser.parse_args()

    exams = load_flagged_exams(args.audit)
    selected = list(exams.items())[: args.limit]
    print(f"{len(exams)} flagged exam(s); running {len(selected)}.")
    for (exam_dir, subject, session), series in selected:
        print(f"  {subject} {session} {exam_dir.name} series={','.join(series)}")
    if args.dry_run:
        return

    args.out.mkdir(parents=True, exist_ok=True)
    summary = []
    for (exam_dir, subject, session), _series in selected:
        print(f"\nRunning dcm2bids: {subject} {session} {exam_dir.name}")
        summary.append(run_exam(exam_dir, subject, session, args.out))

    summary_path = args.out / "ped_retry_summary.csv"
    with summary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary[0].keys()) if summary else [])
        writer.writeheader()
        writer.writerows(summary)

    log_folder = args.out / "dcm2bids_logs"
    log_folder.mkdir(exist_ok=True)
    for job in args.out.iterdir():
        for log in (job / "tmp_dcm2bids" / "log").glob("*.log") if job.is_dir() else []:
            shutil.copy2(log, log_folder / f"{job.name}__{log.name}")
    print(f"\nSummary: {summary_path}\nLogs: {log_folder}")


if __name__ == "__main__":
    main()
