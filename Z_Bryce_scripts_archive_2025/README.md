Script descriptions last updated: May 22 2025

This toolbox is a collection of scripts related to finding and converting MRI data in the Lebel lab from PACS data repositories into BIDS format, stored on the Rundle server. Script descriptions follow.

## init_environment
This file contains common elements across scripts. Included right now are some classes I have defined (Study and ParticipantFolder), along with functions used for fancy logging formatting.

Perhaps most important is the study information stored in this file, including BIDS folder names, study code regex patterns, paths to renaming logs, etc.

## find_unconverted_data.py
This tool aims to find all datasets for each study run by the Lebel lab. For each viable dataset, this tool should check if the dataset has already been successfully converted to BIDS formatting on Rundle, and if not flag all image modalities available for conversion.

## modality_conversion_check.py
This tool finds all subject/session datasets in a BIDS directory, goes back to their raw data in Rundle/Studies, checks all imaging modalities present in the raw dataset and verifies whether each modality was successfully converted to the BIDS dataset.

## convert_all_folders_in_directory.py
A quick shell to facilitate hands-off BIDS conversion. This script is mostly hard-coded, so needs to be adjusted every time it's going to be used to point to the right input data, the right BIDS config file, and the right output destination.


