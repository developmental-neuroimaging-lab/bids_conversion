"""

--- Script Concept ---
For all datasets in a bids directory, go back to their root datasets
(listed in config file), check what image modalities are present in
the raw images, and check that image modality is present in the BIDS
dataset.

Optional (see -d flag): functionality to provide a save destination
and have any raw data missing from BIDS directories to be copied into
that save destination. Files will be organized into sub/ses folders for
ease of dcm2bids conversion following copy.

--- Usage Notes ---

--- Developer Notes ---

--- Future Development ---
    - Check and finish gather_BIDS_folders to pull all subject and session names
    - Maybe add input for study name, and a help message
    - Build function to pull raw folder paths from renaming_log
    - Figure out a way to handle multiple diffusion datasets, and variable b-values between studies
"""

#################################################
#                INITIALIZATION                 #
#################################################
import os, sys, logging, glob, argparse, subprocess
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
                                DWI=["DTI", "DWI"],
                                FMRI=["fMRI", "SE_3MM_MB3"],
                                IHMT=["IHMT"],
                                QSM=["QSM"],#unfinished (no example data at home)
                                ASL=["ASL"],
                                MCDESPOT=["MCDESPOT"]),#unfinished (no example data at home)
                       bids=dict(T1=["anat/*T1w.nii.gz"],
                                T2=["anat/*T2w.nii.gz"],
                                T2star=["anat/*T2star.nii.gz"],
                                DWI=["dwi/*dwi.nii.gz"],
                                FMRI=["func/*.nii.gz"],
                                IHMT=["anat/*ihMT.nii.gz"],
                                QSM=["anat/*QSM"],#unfinished (no example data at home)
                                ASL=["perf/*ASL.nii.gz", "perf/*asl.nii.gz"],
                                MCDESPOT=["anat/*MCDESPOT"]))#unfinished (no example data at home)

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
    parser.add_argument("-d","--destination",
                        type=str,
                        dest="save_destination",
                        required=False,
                        default=None,
                        help="Directory to save raw image files (optional input)")

    return parser.parse_args()

# Very lightweight function here, in case modifications are needed in future
def load_renaming_log_contents(study_name: str):

    renaming_log_path = study_info[study_name].renaming_log_path
    renaming_log_contents = pd.read_csv(renaming_log_path)

    return renaming_log_contents

# Find BIDS directory and gather subject names and sessions
def gather_BIDS_folders(folder_name: str):

    all_bids_folders = list()

    bids_directory = os.path.join("/Volumes/BIDS/",folder_name)

    # For each folder, find raw folder name
    bids_folders = glob.glob("sub-*",root_dir=bids_directory)

    # Find all session folders contained in a subject folder
    for folder in bids_folders:
        folder_filepath = os.path.join(bids_directory,folder)
        session_folders = glob.glob("ses-*",root_dir=folder_filepath)
        # Add each session folder into a list of ParticipantFolder objects
        for session in session_folders:
            all_bids_folders.append(ParticipantFolder(folder,folder_filepath,session=session))

    return all_bids_folders

def pull_raw_folder_name(study_name: str, bids_dataset: ParticipantFolder, renaming_log_contents):

    # dataset example: /Volumes/BIDS/CL_PDP/sub-49a/ses-02y
    bids_sub_filepath = os.path.join("/Volumes/BIDS",study_info[study_name].bids_folder_name,bids_dataset.name)
    bids_ses = bids_dataset.session

    logging.debug(f"Looking for match to subject: {bids_sub_filepath}/{bids_ses} in renaming log")
    logging.debug(f"Checking {study_info[study_name].renaming_log_path} for raw and BIDS folder info")
    logging.debug(f"Expecting Subject Folder to be {bids_sub_filepath}") #Probably remove
    logging.debug(f"Expecting Sorted Folder Name to be {bids_ses}") # Probably remove

    # the below command filters renaming_log_contents and returns a filtered DataFrame.
    # hopefully it only has one matching row, but if not the if/else statement below will catch issues.
    matched_row = renaming_log_contents[
        (renaming_log_contents["Subject Folder"] == bids_sub_filepath) &
        (renaming_log_contents["Sorted Folder Name"] == bids_ses)]

    if not matched_row.empty and matched_row.shape[0] == 1: #shape[0] means the number of rows in filtered DataFrame
        raw_folder_name = matched_row["Original Folder Name"].iloc[0] # This pulls just the value from the filtered DataFrame
        return raw_folder_name
    else:
        logging_add_colour(f"Something went wrong, {len(matched_row)} matches for {bids_dataset.name}/{bids_ses} were found in the renaming log: {study_info[study_name].renaming_log_path}","error","red")
        logging_add_colour(f" ---> Double check this is the most current renaming log, and adjust in init_environment.py if needed","error","red")
        return None

# For each folder pair (BIDS and raw), check if all image modaliites converted successfully
# This will be the meat of the script. check for filenames but don't worry about the ones
# with multiple runs for now
def compare_and_copy_raw_bids_modalities(study_name, sub_folder_raw, sub_folder_bids, modalities_dict, save_destination):

    # -- 1. Declare inventory dict, same format as modalities_dict but will be filled with True and False
    modalities_inventory_dict = {outer_keys: {inner_keys: [] for inner_keys in inner_dict} for outer_keys, inner_dict in modalities_dict.items()}
    logging_add_colour(f" --- Initial modalities inventory dict structure:\n{modalities_inventory_dict}","debug","yellow")

    ## Point to where raw images are stored
    # If we're working with a CL_DEV dataset, those are included in DEVELOPMENT_ACH rather than their study folder
    if "CL_DEV" in sub_folder_raw:
        logging.info(f"CL_DEV folder flagged, looking for {sub_folder_raw} in /Volumes/Studies/DEVELOPMENT_ACH")
        sub_folder_raw_path = os.path.join("/Volumes/Studies/", "catherine_team","MRI_Data","1_Mischellaneous_Datasets","Lebel_Kids_Unsorted", sub_folder_raw)
        #sub_folder_raw_path = os.path.join("/Volumes/Studies/", "DEVELOPMENT_ACH", sub_folder_raw)
    else:
        logging.info(f"Looking for {sub_folder_raw} in /Volumes/Studies/{study_info[study_name].pacs_folder_name}")
        # Assume the folder can be found in RUNDLE Studies folder
        sub_folder_raw_path = os.path.join("/Volumes/Studies/", study_info[study_name].pacs_folder_name, sub_folder_raw)
        # If folder not present in RUNDLE Studies folder, check SFMRRC Datasets folder
        if not os.path.exists(sub_folder_raw_path):
            logging.debug(f"{sub_folder_raw} not found in Rundle: /Volumes/Studies/{study_info[study_name].pacs_folder_name}, looking for {sub_folder_raw} in SFMRRC: /Volumes/Datasets/{study_info[study_name].pacs_folder_name}")
            sub_folder_raw_path = os.path.join("/Volumes/Datasets/", study_info[study_name].pacs_folder_name, sub_folder_raw)
            if not os.path.exists(sub_folder_raw_path):
                logging_add_colour(f"{sub_folder_raw} not found in /Volumes/Studies/{study_info[study_name].pacs_folder_name} or /Volumes/Datasets/{study_info[study_name].pacs_folder_name}!","error","yellow")
                return None
    sub_folder_bids_path = os.path.join(sub_folder_bids.filepath,sub_folder_bids.session)
    # Gather names of all subfolders in raw directory
    raw_folders = glob.glob("*",root_dir=sub_folder_raw_path)
    # BIDS structure is pre-defined, so assumptions are baked into modalities_dict['bids'] definition above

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
        for value in modalities_dict['bids'][key]:
            logging_add_colour(f"Checking for {value} in {sub_folder_bids_path}", "debug",
                               "blue")
            bids_matches = glob.glob(value,root_dir=sub_folder_bids_path)
            # If no bids images have been found yet, check the next value in the modalities_dict (if applicable)
            if modalities_inventory_dict['bids'][key] != True:
                # Below line looks weird, but loads True into inventory dict if
                # anything other than [] is found by glob above
                modalities_inventory_dict['bids'][key] = bids_matches != []

    logging.debug(f" --- Inventory results:\n{modalities_inventory_dict}")

    # -- 3. Check if any conflicts found between raw and bids-formatted inventories
    for key in modalities_inventory_dict['raw']: # Shouldn't matter if I use raw or bids here, they're hard-coded to have the same keys
        if modalities_inventory_dict['raw'] == modalities_inventory_dict['bids']:
            continue
        else:
            # if raw file exists but BIDS does not
            if modalities_inventory_dict['raw'][key] == True and modalities_inventory_dict['bids'][key] == False:
                logging_add_colour(f"{key} raw image folder was found for {sub_folder_raw}, but no BIDS-formatted files were found at {sub_folder_bids.filepath}/{sub_folder_bids.session}!","error","red")
                # NOTE: This could be its own function and we could call it here, would be more easily readable
                if save_destination != None:
                    logging_add_colour(f"...Copying {key} image to {save_destination}/{sub_folder_raw}","info","grey")
                    copy_raw_image(save_destination, sub_folder_raw, sub_folder_raw_path, sub_folder_bids, modalities_dict, key)

            # else if raw file missing but BIDS file found
            elif modalities_inventory_dict['raw'][key] == False and modalities_inventory_dict['bids'][key] == True:
                logging_add_colour(f"BIDS image found for {key} in {sub_folder_bids.filepath}/{sub_folder_bids.session} but raw image folder not found in {sub_folder_raw}. Check your code and modalities_dict['raw'] patterns!","error","magenta")

    # -- 4. If user opts to have the data copied, copy to save destination
    if save_destination != None:
            # if raw file exists but BIDS does not
            if modalities_inventory_dict['raw'][key] == True and modalities_inventory_dict['bids'][key] == False:
                logging_add_colour(f"{key} raw image folder was found for {sub_folder_raw}, but no BIDS-formatted files were found at {sub_folder_bids.filepath}/{sub_folder_bids.session}!","error","red")

def copy_raw_image(save_destination, sub_folder_raw, sub_folder_raw_path, sub_folder_bids, modalities_dict, key):
    # We don't actually have the raw folder name right now, need to find that out 
    # (or multiple if that's the case) then copy those files
    for pattern in modalities_dict['raw'][key]:
        folder_matches = glob.glob(f"*{pattern}*",root_dir=sub_folder_raw_path)
        for match in folder_matches:
            logging_add_colour(f"... Code will copy {os.path.join(sub_folder_raw_path,match)} to {os.path.join(save_destination,sub_folder_bids.name,sub_folder_bids.session)}","debug","grey")
            os.makedirs(os.path.join(save_destination,sub_folder_bids.name,sub_folder_bids.session),exist_ok=True)
            subprocess.run(['rsync',
                            '-vruL',
                            os.path.join(sub_folder_raw_path,match),
                            os.path.join(save_destination,sub_folder_bids.name,sub_folder_bids.session)],
                            check=True)

def main():

    args = parse_input()
    study_name = args.study_name
    save_destination = args.save_destination

    # $ Need to change the setup section below to pull from study classes

    # $ Temporary stuff to develop the compare_raw_bids_modalities function at home
    raw_directory = os.path.join("/Volumes/Studies",study_info[study_name].pacs_folder_name)
    bids_directory = os.path.join("/Volumes/BIDS/",study_info[study_name].bids_folder_name)

    renaming_log_contents = load_renaming_log_contents(study_name)
    all_bids_folders = gather_BIDS_folders(bids_directory) # all_bids_folders full of ParticipantFolder objects
    for sub_folder_bids in all_bids_folders:
        sub_folder_raw = pull_raw_folder_name(study_name, sub_folder_bids, renaming_log_contents)
        logging.debug(f"{sub_folder_raw} should be the match (from {study_info[study_name].renaming_log_path})")

        compare_and_copy_raw_bids_modalities(study_name, sub_folder_raw, sub_folder_bids, modalities_dict, save_destination)

if __name__ == '__main__':
    main()


################################################################
# Chunks to integrate

def collect_participant_image_modalities(study_name):

    for image_folder in study_info[study_name].datasets:

        logging.debug(f"...Getting inventory for {image_folder.name}")
        folder_path = os.path.join(image_folder.filepath,image_folder.name)
        subfolders_list = glob.glob("*",root_dir=folder_path)
        logging.debug(subfolders_list)

        for key in modalities_dict:

            label_patterns = modalities_dict[key]
            for label_pattern in label_patterns:

                matches = [f for f in subfolders_list if label_pattern in f]
                logging.debug(f"key was {key}, pattern was {label_pattern}")
                logging.debug(f"matches were {matches}")

