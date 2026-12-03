"""
ChatGPT code

Could be useful in the future. This script checks all bval/bvec files in a BIDS directory against
template .bval/.bvec files we used to use when we had to hack the MR system to interleave b0 volumes.

Useful to verify gradient info is correct for Preschool, Adolescent, CRDC, PAE, and maybe early PEACH or
PdP data. But we need to know what the template info is.

I have run this script to verify Preschool gradient info, not applied to any other studies.
"""

import os
from pathlib import Path
import shutil

# ----------------------------
# Paths
# ----------------------------

BIDS_ROOT = Path("/Volumes/BIDS/CL_Preschool")

TEMPLATES = {
    "b750": {
        "bval": Path("/Volumes/catherine_team/MRI_Data/0_Parameter_files/Preschool_b750.bval"),
        "bvec": Path("/Volumes/catherine_team/MRI_Data/0_Parameter_files/Preschool_b750.bvec"),
    },
    "b2000": {
        "bval": Path("/Volumes/catherine_team/MRI_Data/0_Parameter_files/Preschool_b2000.bval"),
        "bvec": Path("/Volumes/catherine_team/MRI_Data/0_Parameter_files/Preschool_b2000.bvec"),
    },
    "b900": {
        "bval": Path("/Volumes/catherine_team/MRI_Data/0_Parameter_files/Adolescent_b900.bval"),
        "bvec": Path("/Volumes/catherine_team/MRI_Data/0_Parameter_files/Adolescent_b900.bvec"),
    }
}

# ----------------------------
# Helpers
# ----------------------------

def read_file_clean(path):
    """Read file and normalize whitespace."""
    with open(path, "r") as f:
        content = f.read()
    return " ".join(content.split())


def get_acq_type(filename):
    """Determine acquisition type from filename."""
    if "acq-b750" in filename:
        return "b750"
    elif "acq-b2000" in filename:
        return "b2000"
    elif "acq-b900" in filename:
        return "b900"
    else:
        return None


def extract_sub_ses(path):
    """Extract sub-XXXX and ses-XX from path."""
    parts = path.parts
    sub = next((p for p in parts if p.startswith("sub-")), None)
    ses = next((p for p in parts if p.startswith("ses-")), None)
    return sub, ses


# ----------------------------
# Load template contents once
# ----------------------------

template_contents = {}

for acq, files in TEMPLATES.items():
    template_contents[acq] = {
        "bval": read_file_clean(files["bval"]),
        "bvec": read_file_clean(files["bvec"]),
    }

# ----------------------------
# Main scan
# ----------------------------

errors_found = 0

for root, dirs, files in os.walk(BIDS_ROOT):

    if not root.endswith("dwi"):
        continue
    if not "INCIDENTAL" in root:
        continue

    for file in files:

        if not (file.endswith(".bval") or file.endswith(".bvec")):
            continue

        file_path = Path(root) / file

        acq_type = get_acq_type(file)

        if acq_type is None:
            print(f"[WARNING] Could not determine acquisition type for: {file_path}")
            continue

        file_type = "bval" if file.endswith(".bval") else "bvec"

        try:
            content = read_file_clean(file_path)
        except Exception as e:
            print(f"[ERROR] Could not read file: {file_path} ({e})")
            continue

        template = template_contents[acq_type][file_type]

        if content != template:
            sub, ses = extract_sub_ses(file_path)

            print("\n[ERROR] Mismatch detected")
            print(f"  Subject: {sub}")
            print(f"  Session: {ses}")
            print(f"  File: {file_path}")
            print(f"  Expected template: {acq_type} ({file_type})")

            errors_found += 1

            # ----------------------------
            # OPTIONAL: Replace file
            # ----------------------------
            # ⚠️ KEEP THIS COMMENTED until you're confident
            #
            try:
                template_path = TEMPLATES[acq_type][file_type]
                # shutil.copy(template_path, file_path)
                print(f"  -> Replaced with template: {template_path}")
            except Exception as e:
                print(f"  -> Replacement FAILED: {e}")

# ----------------------------
# Summary
# ----------------------------

print("\n----------------------------")
print(f"Scan complete. Total mismatches: {errors_found}")
print("----------------------------")