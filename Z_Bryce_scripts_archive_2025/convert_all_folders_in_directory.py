"""
# This is bryce's quick script to find all subject datasets in a folder, then run dcm2bids on each subject's folder full of data
# note that this script requires data to be renamed following sub-##/ses-## format to function correctly.

USAGE: Change bids_dir, sourcedata, and config variables to suit your needs, then go to town (run the script).
"""

import subprocess, os

#paste in folder where bids outputs should go
bids_dir = '/Volumes/BIDS-1/CL_PDP/code/BIDS_overhaul_work/synthetic_subjects_BIDSoutput'
#paste in folder with data organized into sub-###/ses-##/ format
sourcedata = '/Volumes/BIDS-1/CL_PDP/code/BIDS_overhaul_work/synthetic_subjects'
#make sure correct config file is chosen depending on your study
config = '/Volumes/BIDS-1/CL_PDP/code/BIDS_overhaul_work/20261117_pdp_YYC_3m5y_311.json'

os.chdir(sourcedata)
subject_list = os.listdir(sourcedata)

for dataset in subject_list:

    if not os.path.isdir(dataset):

        pass

    else:

        print()
        print('----------------------------------------')
        print('...Processing '+dataset)
        print('----------------------------------------')
        print()

        #subject = dataset.split('-')[1].strip() # use if subject folders are currently named '10005' rather than BIDS-conforming 'sub-10005'
        subject = dataset

        sessions = os.listdir(subject)
        print(sessions)

        for session in sessions:
            if session == '.DS_Store':
                pass
            else:
                data_folder = os.path.join(sourcedata,subject,session)

                # command = 'dcm2bids -d '+data_folder+' -p '+subject+' -s '+session+' -c '+config+' -o '+bids_dir
                # ###command = 'dcm2bids -d '+data_folder+' -p '+subject+' -s '+session+' -c '+config+' -o '+bids_dir+' --skip_dcm2niix' #--force_dcm2bids --clobber
                # print(command)
                # os.system(command)
                subprocess.run(["dcm2bids","-d",data_folder,"-p",subject,"-s",session,"-c",config,"-o",bids_dir,"--skip_dcm2niix"])# #--force_dcm2bids --clobber

