
import logging

##############################################
#               CUSTOM CLASSES               #
##############################################
class Study:
    def __init__(self, name, pacs_folder_name, bids_folder_name, study_code_patterns, renaming_log_path):
        self.name = name
        self.pacs_folder_name = pacs_folder_name
        self.bids_folder_name = bids_folder_name
        self.study_code_patterns = study_code_patterns # $ I may not need this, could count on PACS organization to find all folders without needing to specify name patterns
        self.datasets = list() # empty, will be filled with matches later
        self.renaming_log_path = renaming_log_path
class ParticipantFolder:
    def __init__(self, name, filepath, session=None):
        self.name = name # meant to be the participant's folder name
        self.session = session # This field helps handle BIDS datasets, will be ignored unless I add "session=<input info>" to a ParticipantFolder call
        self.filepath = filepath
        self.images = dict() # empty at initiation

#################################################
#               STUDY INFORMATION               #
#################################################
study_info = dict()
study_info["Preschool"] = Study("Preschool",
                             "CL_ACH_PRESCH_01",
                                "CL_Preschool",
                             (r"PS\d\d_\d\d\d",r"CL_DEV_",r"PRESCHOOL",r"PS*"),
                                "/Volumes/BIDS/CL_Preschool/code/PRESCHOOL_BIDS_renaming_log_20251010.csv")
study_info["PDP"] = Study("PDP",
                          "CL_ACH_PDC19P",
                          "CL_PDP",
                          r"PDCP\d\d",
                          "/Volumes/BIDS/CL_PDP/code/PDP_BIDS_renaming_log_20260319.csv")
study_info["PEACH"] = Study("PEACH",
                          "CL_ACH_FASD",
                          "CL_PEACH",
                          r"FC\d\d",
                          "/Volumes/BIDS/CL_PEACH/code/PEACH_BIDS_renaming_log.csv")
# PAE Study is all packed up, confirmed by this code! Leaving the object in here anyway.
study_info["PAE"] = Study("PAE",
                          "CL_ACH_PRENATEXP",
                          "CL_PAE",
                          r"AE\d\d",
                          "/Volumes/BIDS/CL_PAE/code/PAE_BIDS_renaming_log.csv")
study_info["BEAM"] = Study("BEAM",
                          "CL_ACH_BEAM",
                          "CL_BEAM",
                          r"BM*\d\d\d",
                          "/Volumes/BIDS/CL_BEAM/code/BEAM_renaming_log_20260429.csv")


#################################################
#               LOGGING FUNCTIONS               #
#################################################
#Example Usage: logging_header(f"Scraping {pacs_locations} for study folders...")
def logging_header(message):

    border_length = len(message)+8
    border = '-'*border_length

    log_text = '--- \33[95m'+message+'\33[0m ---' # magenta text for headers

    print()
    logging.info(border)
    logging.info(log_text)
    logging.info(border)
    print()

#Example Usage: logging_add_colour("Message goes here","info","magenta")
def logging_add_colour(message, level, colour):

    match colour:
        case "grey":
            color_code = "\33[90m"
        case "red":
            color_code = "\33[91m"
        # case "yellow":
        #     color_code = "\33[103m"
        case "yellow":
            color_code = "\33[93m"
        case "green":
            color_code = "\33[92m"
        case "blue":
            color_code = "\33[94m"
        case "magenta": # magenta text for headers by default (in logging_header function)
            color_code = "\33[95m"
        case _:
            logging.error("\33[91mNot a valid colour choice, review options in logging_add_colour function\33[0m")
            return

    message_with_flair = color_code+message+"\33[0m" #final code returns to black default

    match level:
        case "debug":
            logging.debug(message_with_flair)
        case "info":
            logging.info(message_with_flair)
        case "error":
            logging.error(message_with_flair)
        case "warning":
            logging.warning(message_with_flair)
        case "critical":
            logging.critical(message_with_flair)