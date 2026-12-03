# This script was quickly thrown together to find all T1 and b900 datasets, then print them
# line by line into terminal to give us a list of subjects, sessions, T1 and b900 datasets
# present. We can then copy / paste that list into excel to do whatever.

import os, glob

dir = '/Volumes/catherine_team/MRI_Data/1_Dicoms_for_BIDS_Conversion/PEACH/'

parent_folders = glob.glob(dir+'sub-31*')
parent_folders.append('/Volumes/catherine_team/MRI_Data/1_Dicoms_for_BIDS_Conversion/PEACH/sub-30012') # added to quickly tag on the few
parent_folders.append('/Volumes/catherine_team/MRI_Data/1_Dicoms_for_BIDS_Conversion/PEACH/sub_30014') # subjects that did not match 
parent_folders.append('/Volumes/catherine_team/MRI_Data/1_Dicoms_for_BIDS_Conversion/PEACH/sub_30034') # "sub-31*" naming convention

for parent_folder in parent_folders:
    session_folders = glob.glob(parent_folder+'/ses-03')
    #print(session_folders)
    for session in session_folders:
        message = session.split('/')[-2].split('-')[-1]+' '+session.split('/')[-1].split('-')[-1]
        if glob.glob(session+'/anat/*T1w*nii*') != []:
            message = message+' T1'
        if glob.glob(session+'/dwi/*b900*nii*') != []:
            message = message+' b900'
        print(message)