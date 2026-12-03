"""

--- Script Concept ---
For all datasets in a bids directory, go back to their root datasets
(listed in config file), check what image modalities are present in
the raw images, and check that image modality is present in the BIDS
dataset.

--- Usage Notes ---

--- Developer Notes ---
    - Deviations from main script, to accommodate Vancouver data organization
        a. Removed references to renaming_log spreadsheet, as so far I have been manually
        naming subject and session folders following Vancouver data transfers
        b. Raw data for Vancouver has the same sub-##/ses-## format as BIDS folder, so we
        can pull those values much more easily

--- Future Development ---
    - Maybe add input for study name, and a help message
    - Figure out a way to handle multiple diffusion datasets, and variable b-values between studies
"""

#################################################
#                INITIALIZATION                 #
#################################################
import os, sys, logging, glob, argparse
import pandas as pd

# Import shared environment classes
from init_environment import Study, ParticipantFolder
# Import shared environment variables
from init_environment import study_info
# Import shared environment functions
from init_environment import logging_header, logging_add_colour

logging.basicConfig(stream=sys.stdout, level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
logging_disable = logging.DEBUG
logging.disable(logging_disable) # disables messages of DEBUG level and "below"

# Not factored into modalities yet
    # multiple b values, RPE volumes for DWI
    # SWAN
    # SPECT=["PROBE", "Screen_Save"],
modalities_dict = dict(raw=dict(T1=["BRAVO", "T1", "MPnRAGE"],
                                T2=["T2"],
                                T2star=[r"T2*"],#r to make this a raw string so * is interpreted as an asterisk literal
                                DTI=["DTI"],
                                FMRI=["fMRI"],
                                IHMT=["IHMT"],
                                QSM=["QSM"],#unfinished (no example data at home)
                                ASL=["ASL"],
                                MCDESPOT=["MCDESPOT"]),#unfinished (no example data at home)
                       bids=dict(T1="anat/*T1w.nii.gz",
                                T2="anat/*T2w.nii.gz",
                                T2star="anat/*T2star.nii.gz",
                                DTI="dwi/*dwi.nii.gz",
                                FMRI="func/*fMRI.nii.gz",
                                IHMT="anat/*ihMT.nii.gz",
                                QSM="anat/*QSM",#unfinished (no example data at home)
                                ASL="perf/*ASL.nii.gz",
                                MCDESPOT="anat/*MCDESPOT"))#unfinished (no example data at home)

################################################
#                   ANALYSIS                   #
################################################

def parse_input():

    parser = argparse.ArgumentParser(description=
    """
    This script compares images found in BIDS directories to images found in the DICOM sourcedata folders.
    Right now, the script doesn't care if there are repetitions of a scan, it just checks whether a modality
    exists at all in BIDS .nii.gz and DICOM folders.
    """,
                                     epilog="Usage: python modality_conversion_check_Calgary.py -study <study name>",
                                     formatter_class=argparse.RawTextHelpFormatter)

    parser.add_argument("-s","--study",
                        type=str,
                        dest="study_name",
                        required=True,
                        help="Name of study to run a conversion inventory on. Study details are established in init_environment.py. As of May 26 2025, studies setup are PDP and Preschool.")

    return parser.parse_args()

# Find BIDS directory and gather subject names and sessions
def gather_BIDS_folders(bids_folder_name: str):

    all_bids_folders = list()

    # For each folder, find raw folder name
    bids_folders = glob.glob("sub-*",root_dir=bids_folder_name)

    # Find all session folders contained in a subject folder
    for folder in bids_folders: # folder variable holds: "sub-###"
        folder_filepath = os.path.join(bids_folder_name,folder)
        session_folders = glob.glob("ses-*",root_dir=folder_filepath)
        # Add each session folder into a list of ParticipantFolder objects
        for session in session_folders:
            sub_folder_bids_filepath = os.path.join(folder_filepath,session)
            all_bids_folders.append(ParticipantFolder(folder,sub_folder_bids_filepath,session=session))

    return all_bids_folders

# For each folder pair (BIDS and raw), check if all image modaliites converted successfully
# This will be the meat of the script. check for filenames but don't worry about the ones
# with multiple runs for now
def compare_raw_bids_modalities(sub_folder_bids, raw_directory, modalities_dict):

    # -- 1. Declare inventory dict, same format as modalities_dict but will be filled with True and False
    modalities_inventory_dict = {outer_keys: {inner_keys: [] for inner_keys in inner_dict} for outer_keys, inner_dict in modalities_dict.items()}
    logging_add_colour(f" --- Initial modalities inventory dict structure:\n{modalities_inventory_dict}","debug","yellow")

    # Point to where raw images are stored
    sub_folder_raw = os.path.join(raw_directory, sub_folder_bids.name, sub_folder_bids.session)
    # Gather names of all subfolders in raw directory
    raw_folders = glob.glob("*",root_dir=sub_folder_raw)
    # BIDS structure is pre-defined, so assumptions are baked into modalities_dict['bids'] definition above
    # rather than needing to do a glob.glob in the bids directory as well

    if sub_folder_bids.name == "sub-18905a":
        logging.debug(f"Raw folder name we are searching is {sub_folder_raw}")

    # -- 2. Check for presence of raw folders with matched name patterns, and BIDS files for each modality

    # Loop below checks if the patterns in modalities_dict['raw'] are present in the raw_folders list
    # If they are present, mark True in modalities_inventory_dict['raw']
    # ** Note that since some image modalities can have different raw folder names, values in modalities_dict['raw']
    # are lists rather than just strings, and there is a secondary 'for value in ...' loop below to check each of
    # those folder name patterns is present in raw folder names
    for key in modalities_dict['raw']:
        for value in modalities_dict['raw'][key]:
            if modalities_inventory_dict['raw'][key] != True:
                modalities_inventory_dict['raw'][key] = any(value in item for item in raw_folders)

    # And here we check if any BIDS file exists for each modality.
    for key in modalities_dict['bids']:
        logging_add_colour(f"Checking for {modalities_dict['bids'][key]} in {sub_folder_bids.filepath}","debug","blue")
        bids_matches = glob.glob(modalities_dict['bids'][key],root_dir=sub_folder_bids.filepath)
        # Below line looks weird, but loads True into inventory dict if
        # anything other than [] is found by glob above
        modalities_inventory_dict['bids'][key] = bids_matches != []

    logging_add_colour(f" --- Inventory results:\n{modalities_inventory_dict}","debug","yellow")

    # -- 3. Check if any conflicts found between raw and bids-formatted inventories
    for key in modalities_inventory_dict['raw']: # Shouldn't matter if I use raw or bids here, they're hard-coded to have the same keys
        if modalities_inventory_dict['raw'] == modalities_inventory_dict['bids']:
            continue
        else:
            # if raw file exists but BIDS does not
            if modalities_inventory_dict['raw'][key] == True and modalities_inventory_dict['bids'][key] == False:
                logging_add_colour(f"{sub_folder_bids.name}/{sub_folder_bids.session} -- CONVERSION FAILED? -- {key} raw image folder found for {sub_folder_raw}, but no BIDS images found. Raw folder is in catherine_team/MRI_Data/.../Vancouver-Sorted","error", "red")
            # else if raw file missing but BIDS file found
            elif modalities_inventory_dict['raw'][key] == False and modalities_inventory_dict['bids'][key] == True:
                logging_add_colour(f"{sub_folder_bids.name}/{sub_folder_bids.session} -- RAW IMAGE MISSING -- has {key} image, but raw image folder not found. Check your code and modalities_dict['raw'] patterns!","error","red")

def main():

    args = parse_input()
    study_name = args.study_name

    # $ Need to change the setup section below to pull from study classes
    raw_directory = "/Volumes/catherine_team/MRI_Data/1_Dicoms_for_BIDS_Conversion/PDP/Vancouver-Sorted"
    bids_directory = "/Volumes/BIDS/CL_PDP/site-Vancouver"

    all_bids_folders = gather_BIDS_folders(bids_directory)
    logging.debug("All bids folders we found are:")
    for folder in all_bids_folders:
        logging_add_colour(f"{folder.name}, {folder.session}","debug","yellow")

    # Now that we have identified all BIDS folders, go through one by one checking
    # for successful image modality conversions
    for sub_folder_bids in all_bids_folders:
        #logging_header(f"Checking conversion for {sub_folder_bids.name}/{sub_folder_bids.session}")
        compare_raw_bids_modalities(sub_folder_bids, raw_directory, modalities_dict)

if __name__ == '__main__':
    main()

