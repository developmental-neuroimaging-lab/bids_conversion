"""

--- Script Concept ---
    - User chooses a study, script checks Rundle/Studies and SFMRRC/Datasets folder for
    all datasets in that study. Names are cross-references with BIDS_renaming_log.csv
    stored in Rundle/BIDS/<Study>/code directory. If a raw folder name is included, it
    has been converted to BIDS.
    - Output:
        -- List of all unconverted datasets in terminal
        -- Choice to copy those folders to a directory for batch processing

--- Usage Notes ---
    1. User sets study name at start of main() function
    2. User runs script with no cmd line input arguments
    3. Renaming log needs to be manually appended with the folders flagged by this script

--- Developer Notes ---
    A. Study and ParticipantFolder classes store rich info in one object
        - Study is mostly hard-coded info
    B. I made fancy logging outputs:
        - logging_header prints a magenta message in a box of dashes ---
        - loggin_add_colour prints coloured text, syntax is:
            logging_add_colour("message", logging level, colour (hard coded options)
    C. Study code name patterns (i.e. PS##_###) are harded-coded in study_info initialization
       commands. Keep this in mind if naming conventions change.

--- Future development ---
 *** - Add information from terminal output to renaming log (csv file) ***
 - Key variables in script + Classes
 - Processing steps
 - Add processing steps verbosity throughout script (call out steps and logic)
 - Add help script that pops up when script run with -h flag
 - Dev notes (logging colour meanings, what does debug do)

"""

# ENVIRONMENT SETUP
import os, re, glob, logging, sys, shutil, subprocess, argparse

import pandas as pd
import numpy as np

# Import shared environment classes
from init_environment import Study, ParticipantFolder
# Import shared environment variables
from init_environment import study_info
# Import shared environment functions
from init_environment import logging_header, logging_add_colour

logging.basicConfig(stream=sys.stdout, level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
logging_disable = logging.DEBUG
logging.disable(logging_disable) # disables messages of DEBUG level and "below"

pacs_locations = ("/Volumes/Studies","/Volumes/Datasets")
# $ add check: if these two folders aren't visible, stop the program and ask "are you connected to SFMRRC and Rundle?"

def parse_input():

    parser = argparse.ArgumentParser(description=
    """
    This script produces a list of all raw DICOM data for a study that hasn't undergone BIDS conversion yet for a study.
    The logic of this script is:
        1. Find all subject datasets present for a study in Rundle/Studies and SFMRRC/Datasets.
        2. Pull the contents of a BIDS renaming log (paths established in init_environment.py).
        3. Check if folder names found in step 1 are included in renaming log (meaning they have
        been included in a previous BIDS conversion batch).
        4. Summarize results in two lists:
            - folders_unconverted_list_no_dupes: all raw dicom folder names that are not associated with a BIDS subject/session dataset
            - folders_flagged_list: any raw dicom folder names that include either 0 or multiple instances of study ID and scan date
            (my code is not designed to handle these cases, it's manual from there right now)
        5. Copy all folders from the unconverted list to a user-specified location, to facilitate a BIDS batch conversion.

    The logic of checking the renaming_log has some holes, advantages / disadvantages, but for now this is how things are working.
    """,
                                     epilog="Usage: python find_unconverted_data.py -study <study name>",
                                     formatter_class=argparse.RawTextHelpFormatter)

    parser.add_argument("-s","--study",
                        type=str,
                        dest="study_name",
                        required=True,
                        help="Name of study to run a conversion inventory on. Study details are established in init_environment.py. \nAs of May 26 2025, studies setup are PDP and Preschool.")

    return parser.parse_args()

# Find elements that match study_code_patterns, create a list with all unique elements identified
# by each pattern (no duplicate entries)
def collect_study_participant_folders(study_name : str):

    # Initiate an empty list that we will use to store all
    # folder names that match naming patterns for a study
    datasets_list = list()

    for pacs_path in pacs_locations:

        # First up, wipe the variable we use to collect and track names
        temp_list = list()

        # add the study folder name (set by IT) to the end of the PACS filepath
        study_folder_path = os.path.join(pacs_path,study_info[study_name].pacs_folder_name)

        # $ probably going to have to adjust this to something more specific than just every
        # $ single folder in the PACS study directory, folders like HOROS and .DS_Store file exist there too
        pacs_file_list = glob.glob("*",root_dir=study_folder_path)

        logging.info(f"{study_folder_path} file list is {len(pacs_file_list)} long")

        # Is this not the first run through this loop? Collect names of all folders found so far
        if len(datasets_list) != 0:
            logging.info(f"Searching {pacs_path}, {len(datasets_list)} datasets found so far.")

        for name in pacs_file_list:
            if name not in datasets_list:
                logging.debug(f"...Adding {os.path.join(study_folder_path, name)} to datasets list")
                temp_list.append(ParticipantFolder(name, study_folder_path))# PACS_path))

        # Add all new items found to Study datasets list
        # Use EXTEND rather than APPEND to ensure items are added as separate entries
        datasets_list.extend(temp_list)

    logging.info(f"Found {len(datasets_list)} {study_name} datasets on Rundle and SFMRRC")
    return datasets_list

def has_data_already_been_converted(study_name):

    """
    We check for which folders haven't been converted by looking at the list of raw folder names in the renaming_log for each study
    (raw folder names = folder names from the scanner, in Rundle or SFMRRC PACS)

    :param study_name: Hard-coded in main() below, "PdP", "Preschool", etc..
    :return: folders_unconverted_list_no_dupes - list of all raw folder names that weren't found in renaming log
             folders_flagged_list - list of raw folder names that don't include 1 instance of a study code and 1 instance of a scan date
    """

    renaming_log_contents = pd.read_csv(study_info[study_name].renaming_log_path)
    folders_converted_list = renaming_log_contents["Original Folder Name"].values
    converted_count = 0
    folders_unconverted_list = list()
    folders_flagged_list = list()

    # Initialize study code and date regex patterns, don't add participant ID for now since that
    # will differ between studies (could add field to study class above in the future)
    regex_study_id = re.compile(r'([a-zA-Z]+\d{2}[-_]\d{3})[-_]')
    regex_scan_date = re.compile(r'(\d{8})')

    if study_name == "BEAM":
        regex_study_id = re.compile(r'(BM_[a-zA-Z][-_]\d{3})[-_]')

    for dataset in study_info[study_name].datasets: # find study ID and scan date, look for a match in renaming log. If none found, add to unconverted list or flag as confusing

        # For each dataset, find the study ID and scan date
        # Name of folder is stored in dataset.name
        study_id = regex_study_id.findall(dataset.name) # Note that below, only the first entry is used (so if there were multiple results, only the first is considered / used in this code)
        scan_date = regex_scan_date.findall(dataset.name)

        ### logging.info(f"Study ID is {study_id[0]}")
        logging.debug(f"Searching for {study_id},{scan_date} in folders_converted_list")

        if len(study_id)==1 and len(scan_date)==1:

            # I had troubles with nan values appearing when reading my bids_renaming_log.csv (I had done some
            # manual edits to this file), so the line below will find nan values and exclude them from list
            # of converted folders before we start checking for name matches.
            folders_converted_list = [x for x in folders_converted_list if not (isinstance(x,float) and np.isnan(x))]

            # search for all matches in renaming_log list
            folder_matches_id = [x for x in folders_converted_list if study_id[0] in x] #[0] index means only first entry in study_id (if there were multiple) is used
            #logging.debug(f"ID matches are {folder_matches_id}")
            # find the matching scan date from all entries that contain our study id
            folder_matches_id_date = [x for x in folder_matches_id if scan_date[0] in x] #[0] index means only first entry in scan_date (if there were multiple) is used
            #logging.debug(f"ID and date matches are {folder_matches_id_date}")

            if not folder_matches_id_date:
                logging.debug(f"no match found for {study_id},{scan_date}, adding folder info to list of unconverted data")
                folders_unconverted_list.append(dataset)
            else:
                logging.debug(f"match for {study_id},{scan_date} is {folder_matches_id_date} (incrementing converted_count)")
                converted_count += 1

        else: # if study_id or scan_date is empty or has more than 1 result
            logging_add_colour(f"{dataset.name} produced either multiple or zero results for study_id or scan date info, adding folder info to flagged datasets list","debug","red")
            folders_flagged_list.append(dataset)
            # Notes on reasons for flagging that I've noticed:
            # Study code has no year # (PDCP_022)

    logging.info(f"..After reviewing {study_info[study_name].renaming_log_path}, {converted_count} have already been converted to BIDS format.")
    # Next, cleanup full lists of unconverted and flagged by looking for duplicates and choosing a master folder
    folders_unconverted_list_no_dupes, folders_flagged_list = unconverted_cleanup_duplicates(study_name, folders_unconverted_list, folders_flagged_list, regex_study_id, regex_scan_date)

    return folders_unconverted_list_no_dupes, folders_flagged_list

# Note the function below is called within has_data_already_been_converted
def unconverted_cleanup_duplicates(study_name, folders_unconverted_list, folders_flagged_list, regex_study_id, regex_scan_date):

    logging.info(f"...Cleaning up duplicate entries")

    dataset_matches_dict = dict()
    folders_unconverted_list_no_dupes = set() # This list gets returned to has_data_already_been_converted

    # STEP 1: PULL STUDY ID AND SCAN DATES FROM FOLDER NAME, FIND OTHER FOLDERS WITH SAME INFO
    for folder in folders_unconverted_list:

        study_id = regex_study_id.findall(folder.name) # Note that below, only the first entry is used (so if there were multiple results, only the first is considered / used in this code)
        scan_date = regex_scan_date.findall(folder.name)
        key = study_id[0]+' & '+scan_date[0] # [0] added to convert from single-entry list to string
                                             # (we already know it's a single-entry list from has_data_been_converted
                                             # function above, if statement used to check)

        folder_matches_id = [x for x in folders_unconverted_list if study_id[0] in x.name]
        folder_matches_id_date = [x for x in folder_matches_id if scan_date[0] in x.name] # This is a list of folder names with the
                                                                            # the same study ID and scan dates

        dataset_matches_dict[key] = folder_matches_id_date # key = "study_ID & scan_date"

        logging.debug(f"dataset info {key} matches {len(folder_matches_id_date)} folders:")

        # STEP 2: (still in step 1) CHOOSE 1 FOLDER FROM DUPLICATES BASED ON LOCATION AND FILE COUNT
        filecount = list() # resetting list and index so we can use it in loop below to
        i = 0              # find which folder option contains the most files
                           # (should be only zip archives in there)

        # This little chunk of output was handy, it shows filecounts for each folder,
        # only shows that info if logging level is set to debug
        for folder_match in folder_matches_id_date:
            logging.debug(folder_match.name)
            filecount.append(sum(len(files) for _, _, files in os.walk(os.path.join(folder.filepath,folder.name))))
            logging.debug(f"   - Filecount in folder above is {filecount[i]}")
            i+=1
        if logging_disable == logging.NOTSET: # if debug messages are allowed
            input() # just a pause for user to press enter before script continues

        if len(set(filecount)) == 1: # that means all folders have the same filecount

            filepaths = {x.filepath for x in folder_matches_id_date}
            rundle_path = os.path.join("/Volumes/Studies",study_info[study_name].pacs_folder_name)
            if rundle_path in filepaths:
                folder_matches_id_date_rundle = [item for item in folder_matches_id_date if item.filepath == rundle_path]
                # if multiple folders on Rundle with same ID, date, filecount, just choose the first it's fine
                folders_unconverted_list_no_dupes.add(folder_matches_id_date_rundle[0])

        else: # some folder(s) have more files than the other(s)
            
            logging.debug("One of these folders has more image files than the other(s)")
            folder_matches_mostfiles_bool = [count == max(filecount) for count in filecount]
            # below creates list of all folders matching study ID and scan date with the highest filecount
            folder_matches_id_date_mostfiles = [value for value, condition in zip(folder_matches_id_date, folder_matches_mostfiles_bool) if condition]
            if len(folder_matches_id_date_mostfiles) == 1:
                folders_unconverted_list_no_dupes.add(folder_matches_id_date_mostfiles)
            else:
                rundle_path = os.path.join("/Volumes/Studies", study_info[study_name].pacs_folder_name)
                folder_matches_id_date_mostfiles_rundle = [item for item in folder_matches_id_date_mostfiles if item.filepath == rundle_path][0]
                if folder_matches_id_date_mostfiles_rundle:
                    folders_unconverted_list_no_dupes.add(folder_matches_id_date_mostfiles_rundle)
                else:
                    logging_add_colour("Looks like SFMRRC dataset has more files than Rundle Dataset (this is a hard coded message)","critical","yellow")
                    folder_matches_id_date_mostfiles_sfmrrc = [item for item in folder_matches_id_date_mostfiles if item.filepath != rundle_path][0]
                    folders_unconverted_list_no_dupes.add(folder_matches_id_date_mostfiles_sfmrrc)

    #STEP 3: CHECK IF RESULT IS LOGICAL THEN RETURN THE CULLED LIST

    count_all_folders = len(folders_unconverted_list)
    count_datasets_with_duplicates = sum(len(v) for v in dataset_matches_dict.values()) - len(dataset_matches_dict)
    count_culled_list = len(folders_unconverted_list_no_dupes)

    if (count_all_folders - count_datasets_with_duplicates) == count_culled_list:
        logging_add_colour(f"Duplicate checks complete, we found {count_all_folders} initially, and {len(dataset_matches_dict)}"
                     f" datasets had {count_datasets_with_duplicates} duplicate folders. Final list with no duplicates has"
                     f" {count_culled_list} entries. Dataset counts match is: {(count_all_folders - count_datasets_with_duplicates) == count_culled_list}",
                           "critical","green")
    else:
        logging_add_colour(f"Duplicate checks complete, we found {count_all_folders} initially, and {len(dataset_matches_dict)}"
                     f" datasets had {count_datasets_with_duplicates} duplicate folders. Final list with no duplicates has"
                     f" {count_culled_list} entries. Dataset counts match is: {(count_all_folders - count_datasets_with_duplicates) == count_culled_list}",
                           "critical","red")

    logging.debug("No duplicates list follows")
    for item in folders_unconverted_list_no_dupes:
        logging.debug(item.name)
    logging.debug("study code keys list follows")
    for item in dataset_matches_dict.keys():
        logging.debug(item)

    # The below line is non-negotiable based on how this function is called
    # in has_data_already_been_converted
    return folders_unconverted_list_no_dupes, folders_flagged_list

def report_inventory_results(folders_unconverted_list_no_dupes, folders_flagged_list):

    logging_add_colour(f"*** Datasets needing conversion: ({len(folders_unconverted_list_no_dupes)} datasets)","info","blue")
    for folder in folders_unconverted_list_no_dupes:
        logging.info(f"{folder.name} looks to be unconverted, found here: {folder.filepath}")
    logging_add_colour(f"*** Datasets flagged as problematic: ({len(folders_flagged_list)} datasets)","info","blue")
    for folder in folders_flagged_list:
        logging.info(f"{folder.name} flagged as problematic, found here: {folder.filepath}")

def copy_unconverted_data(folders_converted_list_no_dupes):

    logging_add_colour("To copy unconverted datasets for BIDS batch processing, please paste a destination directory below\n(Or leave blank to end script): ","info","green")
    parent_directory = input().strip()
    if parent_directory == '':
        logging_add_colour("Gotcha, no copying to be done. Script has reached its end!","info","magenta")
    else:
        for folder in folders_converted_list_no_dupes:
            logging.info(f"We will copy {os.path.join(folder.filepath,folder.name)} to {parent_directory}")
            target_directory = os.path.join(folder.filepath,folder.name)
            dataset_directory = os.path.join(parent_directory,folder.name)
            #shutil.copytree(os.path.join(folder.filepath,folder.name),dataset_directory,symlinks=False,dirs_exist_ok=True) #Symlinks = False will copy actual files, not symlinks
            subprocess.run(['rsync','-vruL',target_directory,dataset_directory], check=True)

def main():

    args = parse_input()
    study_name = args.study_name

    #study_name = "PDP"  # $ placeholder for now, working with preschool but this should change to extend to all studies

    logging_header(f"Scraping {pacs_locations} for study folders...")
    study_info[study_name].datasets = collect_study_participant_folders(study_name)
    logging.info(f"After collect_study_participant_folders(), datasets list has {len(study_info[study_name].datasets)} entries.")

    #logging.info(f"--- Checking if all available data has been converted to BIDS ---")
    logging_header("Checking if all available data has been converted to BIDS")
    folders_unconverted_list_no_dupes, folders_flagged_list = has_data_already_been_converted(study_name)

    logging_header('Results of BIDS conversion inventory below!')
    report_inventory_results(folders_unconverted_list_no_dupes, folders_flagged_list)

    copy_unconverted_data(folders_unconverted_list_no_dupes)

if __name__ == '__main__':
    main()