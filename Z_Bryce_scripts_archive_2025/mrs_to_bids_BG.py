# Pipeline for pulling MRS data to BIDS for processing in Osprey
# for PEACH data
# must first connect to Rundle /Studies, /BIDS, and /Pfiles folders'
# to run this script on a batch of subjects, use run_mrs2bids.sh
# to run this script on a single subject do:
# sh mrs_to_bids.sh sub-NNNNN ses-NN STUDY_CODE ScanID DATE ACC_series# Thal_series# PWM_series#
# DATE should be written in format YYYY-MM-DD
# use 2-digit series number(s) with leading 0s if necessary
# arguments must  be provided in order, the same info should be listed in each row of the subject list for running a batch
# to run this script on a batch of subjects, use run_mrs2bids.sh
# Note that MRS processing requires T1 anat data to also be converted to BIDS format, this should be done separately with the other imaging data via dcm2bids
# Meaghan Perdue
# June 2024

# I re-wrote Meaghan's script in python to resolve annoying bash/zsh csv comprehension issues I was having trouble tracking down
"""
CURRENT WORKFLOW TO USE THIS SCRIPT
 - Download updated mrs_tracking_sheet from lab oneDrive
 - Pare down to entries for study of interest, make sure all variables described below in the iterrows() loop are present
 - Save as tab-delimited text and paste filepath in mrs_tracking_sheet below
    - I saved as csv, changed extension to text, then find/replaced all "," with " ". There's probably a better way
 - Change dir_BIDS if needed
 - Review column variables defined in interrows() loop to ensure accuracy
 - Quick readthrough to catch any logic errors as I use this across studies
 - Should be good, run script
"""

import pandas as pd
import os

dir_BIDS='/Volumes/BIDS/CL_PEACH'
dir_MRS='/Volumes/Pfiles'

mrs_tracking_sheet='/Volumes/catherine_team/MRI_Data/Z_BIDS_conversion_code-obsolete/PEACH/MRS_data_tracking_PEACH.txt'
mrs_metadata = pd.read_csv(mrs_tracking_sheet,sep='\t')

for index, row in mrs_metadata.iterrows():

    subject=row[0]
    session=row[1]
    scan_date=row[2]
    exam_id=row[4]
    bin_acc=row[5]
    series_acc=row[6]
    bin_pwm=row[7]
    series_pwm=row[8]
    bin_thal=row[9]
    series_thal=row[10]

    print("-----------------------")
    print(f"...Subject: {subject}")
    print(f"...Session: {session}")
    print(f"...Exam ID: {exam_id}")
    # print(f"Exam ID: {exam_id}")
    # print(f"ACC Series: {series_acc}")
    # print(f"PWM Series: {series_pwm}")
    # print(f"Thal Series: {series_thal}")

    # Create a subject/session folder, mrs sub-folder
    ### mkdir -p dir_BIDS/${1}/${2}/mrs
    os.makedirs(f'{dir_BIDS}/{subject}/{session}/mrs',exist_ok=True)
    # Update directory permissions to allow full access to mrs data for users with access to the BIDS directory
    ### chmod -R 777 dir_BIDS/${1}/${2}/mrs
    command=f'chmod -R 777 {dir_BIDS}/{subject}/{session}/mrs'
    os.system(command)

    # Copy P-file to mrs folder
    # print(f"Bin ACC: {bin_acc}")
    if bin_acc == "y":
        command=f"cp -Rv {dir_MRS}/SPECT-EXAM{exam_id}-{scan_date}/SERIES*{series_acc}/*.7 {dir_BIDS}/{subject}/{session}/mrs/{subject}_{session}_slaser_acc.7"
        print("...Copying ACC data")
        os.system(command)
    else:
        print("...No ACC data recorded")

    # print(f"Bin Thal: {bin_thal}")
    if bin_thal == "y":
        command=f"cp -Rv {dir_MRS}/SPECT-EXAM{exam_id}-{scan_date}/SERIES*{series_thal}/*.7 {dir_BIDS}/{subject}/{session}/mrs/{subject}_{session}_slaser_thal.7"
        print("...Copying Thal data")
        os.system(command)
    else:
        print("...No Thalamus data recorded")

    # print(f"Bin PWM: {bin_pwm}")
    if bin_pwm == "y":
        command=f"cp -Rv {dir_MRS}/SPECT-EXAM{exam_id}-{scan_date}/SERIES*{series_pwm}/*.7 {dir_BIDS}/{subject}/{session}/mrs/{subject}_{session}_slaser_pwm.7"
        print("...Copying PWM data")
        os.system(command)
    else:
        print("...No PWM data recorded")

print("-----------------------\n")