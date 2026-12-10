#!/usr/bin/env python3
"""Copy raw DICOM archives for MISSING_CANDIDATE audit rows into per-error subfolders.

Reads the "Conversion Audit" sheet, selects rows with status MISSING_CANDIDATE,
groups them by identical "notes" text, and copies each source archive (.zip) into
<dest>/<error_subfolder>/. Each error subfolder also gets an error_note.txt with
the note text and a manifest of the images it contains.

Usage:
    python pdp_collect_failed_conversions.py [--dry-run] [--audit PATH] [--dest PATH]
"""
import argparse
import hashlib
import re
import shutil
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

import openpyxl

DEFAULT_AUDIT = "/Volumes/BIDS/CL_PDP_2026-reconvert/code/bids_pdp-reconvert_2026_audit.xlsx"
DEFAULT_DEST = "/Volumes/BIDS/CL_PDP_2026-reconvert/code/bids_convert_fail_workspace"
SHEET = "Conversion Audit"
STATUS = "MISSING_CANDIDATE"
GENERIC_PREFIX = "No matching BIDS NIfTI/JSON output was found."


def folder_name_for_note(note: str) -> str:
    """Readable, filesystem-safe folder name; hash suffix guarantees uniqueness per note."""
    text = (note or "").strip()
    if not text:
        return "no_note"
    detail = text[len(GENERIC_PREFIX):].strip() if text.startswith(GENERIC_PREFIX) else text
    # Prefer the "<rule_id>:<criterion>" part after the last colon-delimited explanation.
    m = re.search(r"verify extra criteria:\s*(.+)$", detail)
    label = m.group(1) if m else detail
    prefix = "no_match__" if text.startswith(GENERIC_PREFIX) else ""
    slug = re.sub(r"[^A-Za-z0-9._=-]+", "_", label).strip("_")[:80]
    if text == GENERIC_PREFIX:
        return "no_matching_bids_output"
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]
    return f"{prefix}{slug}__{digest}"


def unique_dest(folder: Path, src: Path) -> Path:
    """Prefix with the exam folder name so identically named series from different exams don't collide."""
    return folder / f"{src.parent.name}__{src.name}"


def load_rows(audit: Path):
    wb = openpyxl.load_workbook(audit, read_only=True, data_only=True)
    ws = wb[SHEET]
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(rows)]
    idx = {name: i for i, name in enumerate(header)}
    for col in ("status", "source_archive", "notes"):
        if col not in idx:
            sys.exit(f"Column '{col}' not found in sheet '{SHEET}'. Found: {header}")
    for r in rows:
        if r and r[idx["status"]] == STATUS:
            yield {
                "source": r[idx["source_archive"]],
                "note": (r[idx["notes"]] or "").strip() if r[idx["notes"]] else "",
                "subject": r[idx.get("subject", 0)] if "subject" in idx else "",
                "session": r[idx.get("session", 0)] if "session" in idx else "",
                "series": r[idx["series_description"]] if "series_description" in idx else "",
            }


def zip_directory(src: Path, dest: Path):
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(src.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(src.parent))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audit", default=DEFAULT_AUDIT)
    ap.add_argument("--dest", default=DEFAULT_DEST)
    ap.add_argument("--dry-run", action="store_true", help="show what would be copied without writing")
    args = ap.parse_args()

    dest_root = Path(args.dest)
    groups = defaultdict(list)
    for row in load_rows(Path(args.audit)):
        groups[row["note"]].append(row)

    total = sum(len(v) for v in groups.values())
    print(f"{total} {STATUS} rows in {len(groups)} distinct note(s)")

    copied = skipped = missing = 0
    for note, rows in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        folder = dest_root / folder_name_for_note(note)
        print(f"\n[{folder.name}] {len(rows)} image(s)")
        if not args.dry_run:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "error_note.txt").write_text((note or "(empty note)") + "\n", encoding="utf-8")

        seen = set()
        manifest = []
        for row in rows:
            if not row["source"]:
                print("  ! row without source_archive, skipping")
                missing += 1
                continue
            src = Path(str(row["source"]))
            if src in seen:
                continue
            seen.add(src)
            if not src.exists():
                print(f"  ! source not found: {src}")
                missing += 1
                continue
            is_dir = src.is_dir()
            target = unique_dest(folder, src)
            if is_dir:
                target = target.with_name(target.name + ".zip")
            manifest.append(f"{target.name}\t{row['subject']}\t{row['session']}\t{row['series']}\t{src}")
            if target.exists() and not is_dir and target.stat().st_size == src.stat().st_size:
                skipped += 1
                print(f"  = exists, skipping: {target.name}")
                continue
            print(f"  + {src} -> {target.name}")
            if not args.dry_run:
                if is_dir:
                    zip_directory(src, target)
                else:
                    shutil.copy2(src, target)
            copied += 1

        if not args.dry_run and manifest:
            with open(folder / "error_note.txt", "a", encoding="utf-8") as fh:
                fh.write("\nImages in this folder (file\tsubject\tsession\tseries\toriginal path):\n")
                fh.write("\n".join(manifest) + "\n")

    print(f"\nDone{' (dry run)' if args.dry_run else ''}: copied={copied} skipped_existing={skipped} missing_source={missing}")


if __name__ == "__main__":
    main()
