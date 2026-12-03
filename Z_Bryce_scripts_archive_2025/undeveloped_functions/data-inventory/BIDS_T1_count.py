"""
ChatGPT code

To use, adjust bids_root and output_file

This script walks through a BIDS directory and logs every subject/session that has files ending with
T1w.nii.gz. It also counts how many of those files contain rec-PURE and how many do not

Output is a csv with BIDS subject, session, total count, rec-PURE count, raw T1w count
"""

import os
import pandas as pd

# ----------------------------
# CONFIG
# ----------------------------
bids_root = "/Volumes/BIDS/CL_Preschool"
output_file = "~/Desktop/Preschool_t1w_inventory.csv"

# ----------------------------
# STORAGE
# ----------------------------
rows = []

# ----------------------------
# WALK BIDS DIRECTORY
# ----------------------------
for sub in sorted(os.listdir(bids_root)):
    if not sub.startswith("sub-"):
        continue

    sub_path = os.path.join(bids_root, sub)
    if not os.path.isdir(sub_path):
        continue

    for ses in sorted(os.listdir(sub_path)):
        if not ses.startswith("ses-"):
            continue

        ses_path = os.path.join(sub_path, ses)
        if not os.path.isdir(ses_path):
            continue

        anat_path = os.path.join(ses_path, "anat")
        if not os.path.isdir(anat_path):
            continue

        # ----------------------------
        # FIND T1w FILES
        # ----------------------------
        t1_files = [
            f for f in os.listdir(anat_path)
            if f.endswith("T1w.nii.gz")
        ]

        if not t1_files:
            continue

        # ----------------------------
        # COUNT rec-PURE vs others
        # ----------------------------
        pure_count = sum("rec-PURE" in f for f in t1_files)
        non_pure_count = sum("rec-PURE" not in f for f in t1_files)

        # ----------------------------
        # STORE RESULT
        # ----------------------------
        rows.append({
            "subject": sub,
            "session": ses,
            "n_T1w_total": len(t1_files),
            "n_rec-PURE": pure_count,
            "n_non_rec-PURE": non_pure_count
        })

# ----------------------------
# SAVE TO CSV
# ----------------------------
df = pd.DataFrame(rows)
df = df.sort_values(by=["subject", "session"])

df.to_csv(output_file, index=False)

print(f"Saved inventory to: {output_file}")
print(f"Total subject-session pairs: {len(df)}")