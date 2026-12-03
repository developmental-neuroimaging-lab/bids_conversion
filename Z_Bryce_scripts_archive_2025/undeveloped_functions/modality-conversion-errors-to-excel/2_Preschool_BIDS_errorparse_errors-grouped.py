"""
ChatGPT code

To use, run modality_conversion check and paste the terminal output into log_output contents directly below

Output is a spreadsheet with: BIDS Subj, BIDS Ses, Raw_folder name, Error type, Modalities in question
So this is one step further than the "by-line" version of the script, with all errors for each subject grouped into one line.
Example in "bids_error_summary_errors-grouped.xlsx"
Can use this spreadsheet to track down the cause of each error
"""

import re
import pandas as pd
from pathlib import Path

# Your list of log strings
log_output = """2026-04-17 09:32:46,915 - ERROR - T2 raw image folder was found for PS14_006-20140328, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10001/ses-02!
2026-04-17 09:32:47,119 - ERROR - T2 raw image folder was found for PS14_007-20140328, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10002/ses-02!
2026-04-17 09:32:47,202 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_001-20140115, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10006/ses-01!
2026-04-17 09:32:48,313 - ERROR - T2 raw image folder was found for PRESCHOOL_PS14_054-20140724, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10007/ses-02!
2026-04-17 09:32:49,205 - ERROR - T2 raw image folder was found for PS15_040_-_PRESCHOOL-20150704, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10008/ses-04!
2026-04-17 09:32:49,560 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10008/ses-07 but raw image folder not found in PRESCHOOL_17_018-20170715. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:49,560 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10008/ses-07 but raw image folder not found in PRESCHOOL_17_018-20170715. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:49,560 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10008/ses-07 but raw image folder not found in PRESCHOOL_17_018-20170715. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:49,560 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10008/ses-07 but raw image folder not found in PRESCHOOL_17_018-20170715. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:49,560 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10008/ses-07 but raw image folder not found in PRESCHOOL_17_018-20170715. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:49,560 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10008/ses-07 but raw image folder not found in PRESCHOOL_17_018-20170715. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:51,526 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10010/ses-03 but raw image folder not found in PRESCHOOL_-_PS15_014-20150221. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:51,526 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10010/ses-03 but raw image folder not found in PRESCHOOL_-_PS15_014-20150221. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:51,526 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10010/ses-03 but raw image folder not found in PRESCHOOL_-_PS15_014-20150221. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:51,526 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10010/ses-03 but raw image folder not found in PRESCHOOL_-_PS15_014-20150221. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:51,526 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10010/ses-03 but raw image folder not found in PRESCHOOL_-_PS15_014-20150221. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:32:52,511 - ERROR - T2 raw image folder was found for preschool_Imaging_-_ps14_008-20140414, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10011/ses-01!
2026-04-17 09:32:52,851 - ERROR - T2 raw image folder was found for PRESCHOOL_PS14_076-20141110, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10014/ses-02!
2026-04-17 09:32:53,986 - ERROR - T2 raw image folder was found for PRESCHOOL_IMAGING_-_PS14-015-20140710, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10015/ses-01!
2026-04-17 09:32:54,176 - ERROR - T2 raw image folder was found for PRESCHOOL_PS15_066-20150707, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10015/ses-03!
2026-04-17 09:32:54,263 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS16_017-20160122, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10015/ses-04!
2026-04-17 09:32:56,835 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS16_031-20160708, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10021/ses-05!
2026-04-17 09:32:59,066 - ERROR - FMRI raw image folder was found for PRESCHOOL_-_PS14_020-20140611, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10023/ses-01!
2026-04-17 09:33:00,142 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_022-20140612, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10024/ses-01!
2026-04-17 09:33:02,001 - ERROR - T2 raw image folder was found for PRESCHOOL_PS16_057-20160614, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10027/ses-05!
2026-04-17 09:33:03,958 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_039-20150504, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10032/ses-03!
2026-04-17 09:33:04,779 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_034-20140611, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10037/ses-01!
2026-04-17 09:33:04,872 - ERROR - T2 raw image folder was found for PRESCHOOL_PS14_078-20141204, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10037/ses-02!
2026-04-17 09:33:07,920 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10044/ses-08 but raw image folder not found in PS21_011-20210312. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:07,920 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10044/ses-08 but raw image folder not found in PS21_011-20210312. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:07,920 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10044/ses-08 but raw image folder not found in PS21_011-20210312. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:07,920 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10044/ses-08 but raw image folder not found in PS21_011-20210312. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:07,920 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10044/ses-08 but raw image folder not found in PS21_011-20210312. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:07,920 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10044/ses-08 but raw image folder not found in PS21_011-20210312. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:08,398 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_074-20150724, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10045/ses-03!
2026-04-17 09:33:09,714 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10046/ses-08 but raw image folder not found in PS21_012-20210316. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:09,714 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10046/ses-08 but raw image folder not found in PS21_012-20210316. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:09,714 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10046/ses-08 but raw image folder not found in PS21_012-20210316. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:09,714 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10046/ses-08 but raw image folder not found in PS21_012-20210316. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:09,714 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10046/ses-08 but raw image folder not found in PS21_012-20210316. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:09,714 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10046/ses-08 but raw image folder not found in PS21_012-20210316. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:11,418 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_050-20140711, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10051/ses-01!
2026-04-17 09:33:12,060 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10053/ses-05 but raw image folder not found in PRESCHOOL_-_PS16_049-20160929. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:12,060 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10053/ses-05 but raw image folder not found in PRESCHOOL_-_PS16_049-20160929. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:12,060 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10053/ses-05 but raw image folder not found in PRESCHOOL_-_PS16_049-20160929. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:12,060 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10053/ses-05 but raw image folder not found in PRESCHOOL_-_PS16_049-20160929. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:12,060 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10053/ses-05 but raw image folder not found in PRESCHOOL_-_PS16_049-20160929. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:12,060 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10053/ses-05 but raw image folder not found in PRESCHOOL_-_PS16_049-20160929. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:13,589 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10054/ses-07 but raw image folder not found in PRESCHOOL_-_PS18_039-20181102. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:13,589 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10054/ses-07 but raw image folder not found in PRESCHOOL_-_PS18_039-20181102. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:13,589 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10054/ses-07 but raw image folder not found in PRESCHOOL_-_PS18_039-20181102. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:13,589 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10054/ses-07 but raw image folder not found in PRESCHOOL_-_PS18_039-20181102. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:13,590 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10054/ses-07 but raw image folder not found in PRESCHOOL_-_PS18_039-20181102. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:13,590 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10054/ses-07 but raw image folder not found in PRESCHOOL_-_PS18_039-20181102. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:16,902 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_065-20140825, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10062/ses-01!
2026-04-17 09:33:17,111 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_141-20150305, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10064/ses-02!
2026-04-17 09:33:19,241 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_061-20140822, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10066/ses-01!
2026-04-17 09:33:19,342 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_005-20150217, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10066/ses-02!
2026-04-17 09:33:19,444 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_102-20150728, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10066/ses-03!
2026-04-17 09:33:19,777 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_090-20150807, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10067/ses-02!
2026-04-17 09:33:20,303 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS17_003-20170214, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10067/ses-05!
2026-04-17 09:33:21,141 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_072-20140909, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10069/ses-01!
2026-04-17 09:33:22,326 - ERROR - T2 raw image folder was found for PS15_011-20150311, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10074/ses-02!
2026-04-17 09:33:22,478 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10075/ses-01 but raw image folder not found in PRESCHOOL_IMAGING-_PS14_088-20141015. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:22,478 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10075/ses-01 but raw image folder not found in PRESCHOOL_IMAGING-_PS14_088-20141015. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:22,478 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10075/ses-01 but raw image folder not found in PRESCHOOL_IMAGING-_PS14_088-20141015. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:23,432 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_093-20141103, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10079/ses-01!
2026-04-17 09:33:23,554 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10079/ses-02 but raw image folder not found in PRESCHOOL_IMAGING_PS15_029-20150413. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:23,554 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10079/ses-02 but raw image folder not found in PRESCHOOL_IMAGING_PS15_029-20150413. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:23,554 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10079/ses-02 but raw image folder not found in PRESCHOOL_IMAGING_PS15_029-20150413. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:23,918 - ERROR - T2 raw image folder was found for PRESCHOOL_PS16_079-20161017, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10079/ses-05!
2026-04-17 09:33:26,888 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_098-20141104, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10083/ses-01!
2026-04-17 09:33:28,019 - ERROR - T2 raw image folder was found for PRESCHOOL_IMAGING_-_PS14_100-20141024, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10085/ses-01!
2026-04-17 09:33:35,782 - ERROR - ASL raw image folder was found for PRESCHOOL_-_PS14_080-20141206, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10097/ses-01!
2026-04-17 09:33:36,250 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10097/ses-05 but raw image folder not found in PRESCHOOL-PS17_017-20170527. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:36,251 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10097/ses-05 but raw image folder not found in PRESCHOOL-PS17_017-20170527. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:36,251 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10097/ses-05 but raw image folder not found in PRESCHOOL-PS17_017-20170527. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:36,251 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10097/ses-05 but raw image folder not found in PRESCHOOL-PS17_017-20170527. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:36,251 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10097/ses-05 but raw image folder not found in PRESCHOOL-PS17_017-20170527. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:36,251 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10097/ses-05 but raw image folder not found in PRESCHOOL-PS17_017-20170527. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:38,403 - ERROR - DWI raw image folder was found for PRESCHOOL-PS19_019-20190403, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10104/ses-06!
2026-04-17 09:33:38,463 - ERROR - T2 raw image folder was found for PRESCHOOL_PS14_130-20141128, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10105/ses-01!
2026-04-17 09:33:38,911 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_036-20150410, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10107/ses-02!
2026-04-17 09:33:39,563 - ERROR - T2 raw image folder was found for PS15_050-20150418, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10109/ses-02!
2026-04-17 09:33:39,953 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10109/ses-06 but raw image folder not found in PRESCHOOL-PS17_044-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:39,953 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10109/ses-06 but raw image folder not found in PRESCHOOL-PS17_044-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:39,953 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10109/ses-06 but raw image folder not found in PRESCHOOL-PS17_044-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:39,953 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10109/ses-06 but raw image folder not found in PRESCHOOL-PS17_044-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:39,953 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10109/ses-06 but raw image folder not found in PRESCHOOL-PS17_044-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:41,369 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS14_143-20141222, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10112/ses-01!
2026-04-17 09:33:41,567 - ERROR - T2 raw image folder was found for PS15_054-20150605, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10114/ses-02!
2026-04-17 09:33:41,636 - ERROR - T2 raw image folder was found for PS15_055-20150605, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10115/ses-01!
2026-04-17 09:33:42,303 - INFO - CL_DEV folder flagged, looking for CL_DEV_001-20150522 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:42,426 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-04 but raw image folder not found in CL_DEV_001-20150522. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,427 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-04 but raw image folder not found in CL_DEV_001-20150522. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,427 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-04 but raw image folder not found in CL_DEV_001-20150522. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,427 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-04 but raw image folder not found in CL_DEV_001-20150522. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,427 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-04 but raw image folder not found in CL_DEV_001-20150522. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,566 - INFO - CL_DEV folder flagged, looking for CL_DEV_004-20150904 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:42,656 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-06 but raw image folder not found in CL_DEV_004-20150904. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,656 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-06 but raw image folder not found in CL_DEV_004-20150904. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,656 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-06 but raw image folder not found in CL_DEV_004-20150904. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,656 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-06 but raw image folder not found in CL_DEV_004-20150904. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,656 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-06 but raw image folder not found in CL_DEV_004-20150904. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,656 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-06 but raw image folder not found in CL_DEV_004-20150904. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,657 - INFO - CL_DEV folder flagged, looking for CL_DEV_005-20151022 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:42,757 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-07 but raw image folder not found in CL_DEV_005-20151022. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,757 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-07 but raw image folder not found in CL_DEV_005-20151022. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,757 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-07 but raw image folder not found in CL_DEV_005-20151022. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,757 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-07 but raw image folder not found in CL_DEV_005-20151022. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,757 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-07 but raw image folder not found in CL_DEV_005-20151022. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,758 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-07 but raw image folder not found in CL_DEV_005-20151022. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,759 - INFO - CL_DEV folder flagged, looking for CL_DEV_007-20151204 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:42,841 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-08 but raw image folder not found in CL_DEV_007-20151204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,841 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-08 but raw image folder not found in CL_DEV_007-20151204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,841 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-08 but raw image folder not found in CL_DEV_007-20151204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,841 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-08 but raw image folder not found in CL_DEV_007-20151204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,841 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-08 but raw image folder not found in CL_DEV_007-20151204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,841 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-08 but raw image folder not found in CL_DEV_007-20151204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,843 - INFO - CL_DEV folder flagged, looking for CL_DEV_008-20160127 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:42,946 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-09 but raw image folder not found in CL_DEV_008-20160127. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,946 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-09 but raw image folder not found in CL_DEV_008-20160127. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,946 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-09 but raw image folder not found in CL_DEV_008-20160127. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,946 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-09 but raw image folder not found in CL_DEV_008-20160127. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,946 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-09 but raw image folder not found in CL_DEV_008-20160127. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,946 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-09 but raw image folder not found in CL_DEV_008-20160127. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:42,948 - INFO - CL_DEV folder flagged, looking for CL_DEV_010-20160429 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,032 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-10 but raw image folder not found in CL_DEV_010-20160429. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,032 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-10 but raw image folder not found in CL_DEV_010-20160429. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,032 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-10 but raw image folder not found in CL_DEV_010-20160429. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,033 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-10 but raw image folder not found in CL_DEV_010-20160429. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,033 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-10 but raw image folder not found in CL_DEV_010-20160429. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,033 - INFO - CL_DEV folder flagged, looking for CL_DEV_012-20161004 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,144 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-11 but raw image folder not found in CL_DEV_012-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,144 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-11 but raw image folder not found in CL_DEV_012-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,144 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-11 but raw image folder not found in CL_DEV_012-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,144 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-11 but raw image folder not found in CL_DEV_012-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,144 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-11 but raw image folder not found in CL_DEV_012-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,144 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-11 but raw image folder not found in CL_DEV_012-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,146 - INFO - CL_DEV folder flagged, looking for CL_DEV_015-20170113 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,264 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-12 but raw image folder not found in CL_DEV_015-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,264 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-12 but raw image folder not found in CL_DEV_015-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,264 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-12 but raw image folder not found in CL_DEV_015-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,264 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-12 but raw image folder not found in CL_DEV_015-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,264 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-12 but raw image folder not found in CL_DEV_015-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,264 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-12 but raw image folder not found in CL_DEV_015-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,265 - INFO - CL_DEV folder flagged, looking for CL_DEV_017-20170224 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,392 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-13 but raw image folder not found in CL_DEV_017-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,393 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-13 but raw image folder not found in CL_DEV_017-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,393 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-13 but raw image folder not found in CL_DEV_017-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,393 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-13 but raw image folder not found in CL_DEV_017-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,393 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-13 but raw image folder not found in CL_DEV_017-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,393 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-13 but raw image folder not found in CL_DEV_017-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,394 - INFO - CL_DEV folder flagged, looking for CL_DEV_019-20170421 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,446 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-14 but raw image folder not found in CL_DEV_019-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,446 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-14 but raw image folder not found in CL_DEV_019-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,446 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-14 but raw image folder not found in CL_DEV_019-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,446 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-14 but raw image folder not found in CL_DEV_019-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,447 - INFO - CL_DEV folder flagged, looking for CL_DEV_020-20170616 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,514 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-15 but raw image folder not found in CL_DEV_020-20170616. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,514 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-15 but raw image folder not found in CL_DEV_020-20170616. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,514 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-15 but raw image folder not found in CL_DEV_020-20170616. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,514 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-15 but raw image folder not found in CL_DEV_020-20170616. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,515 - INFO - CL_DEV folder flagged, looking for CL_DEV_022-20170914 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,592 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-16 but raw image folder not found in CL_DEV_022-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,592 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-16 but raw image folder not found in CL_DEV_022-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,592 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-16 but raw image folder not found in CL_DEV_022-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,592 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-16 but raw image folder not found in CL_DEV_022-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,592 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-16 but raw image folder not found in CL_DEV_022-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,592 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-16 but raw image folder not found in CL_DEV_022-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,594 - INFO - CL_DEV folder flagged, looking for CL_DEV_024-20171220 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,689 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-17 but raw image folder not found in CL_DEV_024-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,690 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-17 but raw image folder not found in CL_DEV_024-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,690 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-17 but raw image folder not found in CL_DEV_024-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,690 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-17 but raw image folder not found in CL_DEV_024-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,690 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-17 but raw image folder not found in CL_DEV_024-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,690 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-17 but raw image folder not found in CL_DEV_024-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,691 - INFO - CL_DEV folder flagged, looking for CL_DEV_027-20180206 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,773 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-18 but raw image folder not found in CL_DEV_027-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,774 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-18 but raw image folder not found in CL_DEV_027-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,774 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-18 but raw image folder not found in CL_DEV_027-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,774 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-18 but raw image folder not found in CL_DEV_027-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,774 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-18 but raw image folder not found in CL_DEV_027-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,774 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-18 but raw image folder not found in CL_DEV_027-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,775 - INFO - CL_DEV folder flagged, looking for CL_DEV_032-20180418 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:43,885 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-19 but raw image folder not found in CL_DEV_032-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,885 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-19 but raw image folder not found in CL_DEV_032-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,885 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-19 but raw image folder not found in CL_DEV_032-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,885 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-19 but raw image folder not found in CL_DEV_032-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,885 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-19 but raw image folder not found in CL_DEV_032-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,885 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-19 but raw image folder not found in CL_DEV_032-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:43,886 - INFO - CL_DEV folder flagged, looking for CL_DEV_034-20180801 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:44,047 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-20 but raw image folder not found in CL_DEV_034-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,047 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-20 but raw image folder not found in CL_DEV_034-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,047 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-20 but raw image folder not found in CL_DEV_034-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,047 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-20 but raw image folder not found in CL_DEV_034-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,047 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-20 but raw image folder not found in CL_DEV_034-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,047 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-20 but raw image folder not found in CL_DEV_034-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,049 - INFO - CL_DEV folder flagged, looking for CL_DEV_038-20190201 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:44,104 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-21 but raw image folder not found in CL_DEV_038-20190201. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,104 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-21 but raw image folder not found in CL_DEV_038-20190201. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,104 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-21 but raw image folder not found in CL_DEV_038-20190201. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,104 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-21 but raw image folder not found in CL_DEV_038-20190201. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,104 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-21 but raw image folder not found in CL_DEV_038-20190201. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,105 - INFO - CL_DEV folder flagged, looking for CL_DEV_043-20190524 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:44,384 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-22 but raw image folder not found in CL_DEV_043-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,384 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-22 but raw image folder not found in CL_DEV_043-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,384 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-22 but raw image folder not found in CL_DEV_043-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,384 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-22 but raw image folder not found in CL_DEV_043-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,384 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-22 but raw image folder not found in CL_DEV_043-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,386 - INFO - CL_DEV folder flagged, looking for CL_DEV_040-20190811 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:44,494 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-23 but raw image folder not found in CL_DEV_040-20190811. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,495 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-23 but raw image folder not found in CL_DEV_040-20190811. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,495 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-23 but raw image folder not found in CL_DEV_040-20190811. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,495 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-23 but raw image folder not found in CL_DEV_040-20190811. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,495 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10117/ses-23 but raw image folder not found in CL_DEV_040-20190811. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,496 - INFO - CL_DEV folder flagged, looking for CL_DEV_046-20190812 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:44,625 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-24 but raw image folder not found in CL_DEV_046-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,625 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-24 but raw image folder not found in CL_DEV_046-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,625 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-24 but raw image folder not found in CL_DEV_046-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,625 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-24 but raw image folder not found in CL_DEV_046-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,625 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-24 but raw image folder not found in CL_DEV_046-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,626 - INFO - CL_DEV folder flagged, looking for CL_DEV_51-20211126 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:44,734 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-25 but raw image folder not found in CL_DEV_51-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,734 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10117/ses-25 but raw image folder not found in CL_DEV_51-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,734 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-25 but raw image folder not found in CL_DEV_51-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,734 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10117/ses-25 but raw image folder not found in CL_DEV_51-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,734 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10117/ses-25 but raw image folder not found in CL_DEV_51-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:44,735 - INFO - CL_DEV folder flagged, looking for CL_DEV_056-20221121 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:44,817 - INFO - CL_DEV folder flagged, looking for CL_DEV_059-20230519 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:44,907 - INFO - CL_DEV folder flagged, looking for CL_DEV_062-20230927 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:45,647 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_093-20150730, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10121/ses-02!
2026-04-17 09:33:45,744 - ERROR - T2 raw image folder was found for PRESCHOOL_PS16_006-20160118, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10121/ses-03!
2026-04-17 09:33:45,969 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10121/ses-05 but raw image folder not found in PRESCHOOL_-PS17_016-20170427. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:45,969 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10121/ses-05 but raw image folder not found in PRESCHOOL_-PS17_016-20170427. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:45,969 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10121/ses-05 but raw image folder not found in PRESCHOOL_-PS17_016-20170427. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:45,969 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10121/ses-05 but raw image folder not found in PRESCHOOL_-PS17_016-20170427. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:45,969 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10121/ses-05 but raw image folder not found in PRESCHOOL_-PS17_016-20170427. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:45,969 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10121/ses-05 but raw image folder not found in PRESCHOOL_-PS17_016-20170427. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:46,082 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10121/ses-06 but raw image folder not found in PRESCHOOL-PS17_051-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:46,082 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10121/ses-06 but raw image folder not found in PRESCHOOL-PS17_051-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:46,082 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10121/ses-06 but raw image folder not found in PRESCHOOL-PS17_051-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:46,082 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10121/ses-06 but raw image folder not found in PRESCHOOL-PS17_051-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:46,082 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10121/ses-06 but raw image folder not found in PRESCHOOL-PS17_051-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:46,082 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10121/ses-06 but raw image folder not found in PRESCHOOL-PS17_051-20171104. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:47,692 - ERROR - IHMT raw image folder was found for PS22_027-20221213, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10122/ses-10!
2026-04-17 09:33:47,855 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_089-20150918, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10123/ses-02!
2026-04-17 09:33:48,132 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_035-20150425, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10126/ses-01!
2026-04-17 09:33:48,257 - ERROR - T2 raw image folder was found for Preschool_-_PS15_100-20151024, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10126/ses-02!
2026-04-17 09:33:48,340 - ERROR - T2 raw image folder was found for PRESCHOL_-_PS16_029-20160418, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10126/ses-03!
2026-04-17 09:33:48,882 - ERROR - T2 raw image folder was found for PS15_038-20150418, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10127/ses-01!
2026-04-17 09:33:49,059 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_106-20151021, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10127/ses-02!
2026-04-17 09:33:49,983 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS15_122-20150923, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10128/ses-02!
2026-04-17 09:33:50,076 - ERROR - T2 raw image folder was found for PRESCHOOL_PS16-035-20160321, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10128/ses-03!
2026-04-17 09:33:50,712 - ERROR - T2 raw image folder was found for PRESCHOOL_-PS15_132-20151123, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10132/ses-02!
2026-04-17 09:33:50,790 - ERROR - T2 raw image folder was found for PRESCHOOL_PS16_048-20160615, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10132/ses-03!
2026-04-17 09:33:51,377 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10133/ses-05 but raw image folder not found in 30017-FC20_003-20200125. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,377 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10133/ses-05 but raw image folder not found in 30017-FC20_003-20200125. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,377 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10133/ses-05 but raw image folder not found in 30017-FC20_003-20200125. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,377 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10133/ses-05 but raw image folder not found in 30017-FC20_003-20200125. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,377 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10133/ses-05 but raw image folder not found in 30017-FC20_003-20200125. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,377 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10133/ses-05 but raw image folder not found in 30017-FC20_003-20200125. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,379 - INFO - CL_DEV folder flagged, looking for CL_DEV_002-20150611 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:51,447 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10134/ses-01 but raw image folder not found in CL_DEV_002-20150611. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,447 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10134/ses-01 but raw image folder not found in CL_DEV_002-20150611. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,447 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10134/ses-01 but raw image folder not found in CL_DEV_002-20150611. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,447 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10134/ses-01 but raw image folder not found in CL_DEV_002-20150611. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,447 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10134/ses-01 but raw image folder not found in CL_DEV_002-20150611. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,447 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10134/ses-01 but raw image folder not found in CL_DEV_002-20150611. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:51,906 - INFO - CL_DEV folder flagged, looking for CL_DEV_009-20160428 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,000 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-01 but raw image folder not found in CL_DEV_009-20160428. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,000 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-01 but raw image folder not found in CL_DEV_009-20160428. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,000 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-01 but raw image folder not found in CL_DEV_009-20160428. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,000 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-01 but raw image folder not found in CL_DEV_009-20160428. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,000 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-01 but raw image folder not found in CL_DEV_009-20160428. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,002 - INFO - CL_DEV folder flagged, looking for CL_DEV_011-20161004 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,142 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-02 but raw image folder not found in CL_DEV_011-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,142 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-02 but raw image folder not found in CL_DEV_011-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,142 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-02 but raw image folder not found in CL_DEV_011-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,142 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-02 but raw image folder not found in CL_DEV_011-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,142 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-02 but raw image folder not found in CL_DEV_011-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,142 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-02 but raw image folder not found in CL_DEV_011-20161004. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,144 - INFO - CL_DEV folder flagged, looking for CL_DEV_013-20170102 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,184 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-03 but raw image folder not found in CL_DEV_013-20170102. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,187 - INFO - CL_DEV folder flagged, looking for CL_DEV_014-20170113 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,319 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-04 but raw image folder not found in CL_DEV_014-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,319 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-04 but raw image folder not found in CL_DEV_014-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,319 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-04 but raw image folder not found in CL_DEV_014-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,319 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-04 but raw image folder not found in CL_DEV_014-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,319 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-04 but raw image folder not found in CL_DEV_014-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,320 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-04 but raw image folder not found in CL_DEV_014-20170113. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,321 - INFO - CL_DEV folder flagged, looking for CL_DEV_016-20170224 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,448 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-05 but raw image folder not found in CL_DEV_016-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,448 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-05 but raw image folder not found in CL_DEV_016-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,449 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-05 but raw image folder not found in CL_DEV_016-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,449 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-05 but raw image folder not found in CL_DEV_016-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,449 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-05 but raw image folder not found in CL_DEV_016-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,449 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-05 but raw image folder not found in CL_DEV_016-20170224. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,451 - INFO - CL_DEV folder flagged, looking for CL_DEV_018-20170421 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,559 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-06 but raw image folder not found in CL_DEV_018-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,560 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-06 but raw image folder not found in CL_DEV_018-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,560 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-06 but raw image folder not found in CL_DEV_018-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,560 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-06 but raw image folder not found in CL_DEV_018-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,560 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-06 but raw image folder not found in CL_DEV_018-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,560 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-06 but raw image folder not found in CL_DEV_018-20170421. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,561 - INFO - CL_DEV folder flagged, looking for CL_DEV_021-20170616 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,625 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-07 but raw image folder not found in CL_DEV_021-20170616. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,625 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-07 but raw image folder not found in CL_DEV_021-20170616. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,625 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-07 but raw image folder not found in CL_DEV_021-20170616. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,625 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-07 but raw image folder not found in CL_DEV_021-20170616. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,627 - INFO - CL_DEV folder flagged, looking for CL_DEV_023-20170914 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,733 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-08 but raw image folder not found in CL_DEV_023-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,733 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-08 but raw image folder not found in CL_DEV_023-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,733 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-08 but raw image folder not found in CL_DEV_023-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,733 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-08 but raw image folder not found in CL_DEV_023-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,734 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-08 but raw image folder not found in CL_DEV_023-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,734 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-08 but raw image folder not found in CL_DEV_023-20170914. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,736 - INFO - CL_DEV folder flagged, looking for CL_DEV_025-20171220 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,852 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-09 but raw image folder not found in CL_DEV_025-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,852 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-09 but raw image folder not found in CL_DEV_025-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,853 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-09 but raw image folder not found in CL_DEV_025-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,853 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-09 but raw image folder not found in CL_DEV_025-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,853 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-09 but raw image folder not found in CL_DEV_025-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,853 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-09 but raw image folder not found in CL_DEV_025-20171220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,854 - INFO - CL_DEV folder flagged, looking for CL_DEV_028-20180206 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:52,926 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-10 but raw image folder not found in CL_DEV_028-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,926 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-10 but raw image folder not found in CL_DEV_028-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,926 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-10 but raw image folder not found in CL_DEV_028-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,926 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-10 but raw image folder not found in CL_DEV_028-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,926 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-10 but raw image folder not found in CL_DEV_028-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,927 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-10 but raw image folder not found in CL_DEV_028-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:52,928 - INFO - CL_DEV folder flagged, looking for CL_DEV_031-20180418 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,035 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-11 but raw image folder not found in CL_DEV_031-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,035 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-11 but raw image folder not found in CL_DEV_031-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,035 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-11 but raw image folder not found in CL_DEV_031-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,035 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-11 but raw image folder not found in CL_DEV_031-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,035 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-11 but raw image folder not found in CL_DEV_031-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,035 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-11 but raw image folder not found in CL_DEV_031-20180418. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,037 - INFO - CL_DEV folder flagged, looking for CL_DEV_035-20180808 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,197 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-12 but raw image folder not found in CL_DEV_035-20180808. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,197 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-12 but raw image folder not found in CL_DEV_035-20180808. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,197 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-12 but raw image folder not found in CL_DEV_035-20180808. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,197 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-12 but raw image folder not found in CL_DEV_035-20180808. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,197 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-12 but raw image folder not found in CL_DEV_035-20180808. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,198 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-12 but raw image folder not found in CL_DEV_035-20180808. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,199 - INFO - CL_DEV folder flagged, looking for CL_DEV_036-20181204 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,252 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-13 but raw image folder not found in CL_DEV_036-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,252 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-13 but raw image folder not found in CL_DEV_036-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,252 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-13 but raw image folder not found in CL_DEV_036-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,252 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-13 but raw image folder not found in CL_DEV_036-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,252 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-13 but raw image folder not found in CL_DEV_036-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,253 - INFO - CL_DEV folder flagged, looking for CL_DEV_042-20190524 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,325 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-15 but raw image folder not found in CL_DEV_042-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,325 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-15 but raw image folder not found in CL_DEV_042-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,325 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-15 but raw image folder not found in CL_DEV_042-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,325 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-15 but raw image folder not found in CL_DEV_042-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,325 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-15 but raw image folder not found in CL_DEV_042-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,326 - INFO - CL_DEV folder flagged, looking for CL_DEV_045-20190812 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,414 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-16 but raw image folder not found in CL_DEV_045-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,414 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-16 but raw image folder not found in CL_DEV_045-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,414 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-16 but raw image folder not found in CL_DEV_045-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,414 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-16 but raw image folder not found in CL_DEV_045-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,414 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10136/ses-16 but raw image folder not found in CL_DEV_045-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,416 - INFO - CL_DEV folder flagged, looking for CL_DEV_048-20191220 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,485 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-17 but raw image folder not found in CL_DEV_048-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,485 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-17 but raw image folder not found in CL_DEV_048-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,485 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-17 but raw image folder not found in CL_DEV_048-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,485 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-17 but raw image folder not found in CL_DEV_048-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,485 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10136/ses-17 but raw image folder not found in CL_DEV_048-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,487 - INFO - CL_DEV folder flagged, looking for CL_DEV_050-20211126 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,562 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-18 but raw image folder not found in CL_DEV_050-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,562 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10136/ses-18 but raw image folder not found in CL_DEV_050-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,562 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-18 but raw image folder not found in CL_DEV_050-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,562 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10136/ses-18 but raw image folder not found in CL_DEV_050-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:33:53,564 - INFO - CL_DEV folder flagged, looking for CL_DEV_053-20220617 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,683 - INFO - CL_DEV folder flagged, looking for CL_DEV_055-20221121 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,797 - INFO - CL_DEV folder flagged, looking for CL_DEV_058-20230519 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:53,895 - INFO - CL_DEV folder flagged, looking for CL_DEV_061-20230927 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:33:54,951 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS16_064-20160706, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10139/ses-01!
2026-04-17 09:33:55,028 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS17_004-20170216, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10139/ses-02!
2026-04-17 09:33:55,126 - ERROR - T2 raw image folder was found for PRESCHOOL_PS18_006-20180215, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10139/ses-03!
2026-04-17 09:33:55,830 - ERROR - T2 raw image folder was found for PRESCHOOL-0969-10-1-20160328, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10141/ses-01!
2026-04-17 09:33:56,440 - ERROR - T2 raw image folder was found for PRESCHOOL_-_PS1168-10-1-20160422, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10144/ses-01!
2026-04-17 09:34:00,196 - ERROR - T2 raw image folder was found for PRESCHOOL_PS1361-10-1-20160922, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10152/ses-01!
2026-04-17 09:34:00,859 - ERROR - T2 raw image folder was found for PRESCHOOL_PS1413-10-01-20170209, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10154/ses-01!
2026-04-17 09:34:02,018 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10159/ses-01 but raw image folder not found in PRESCHOOL_-_PS0322-10-2-20161026. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:02,018 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10159/ses-01 but raw image folder not found in PRESCHOOL_-_PS0322-10-2-20161026. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:02,018 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10159/ses-01 but raw image folder not found in PRESCHOOL_-_PS0322-10-2-20161026. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:02,018 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10159/ses-01 but raw image folder not found in PRESCHOOL_-_PS0322-10-2-20161026. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:02,018 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10159/ses-01 but raw image folder not found in PRESCHOOL_-_PS0322-10-2-20161026. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:04,168 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10163/ses-01 but raw image folder not found in PRESCHOOL-PS1477-10-1-20161025. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:04,168 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10163/ses-01 but raw image folder not found in PRESCHOOL-PS1477-10-1-20161025. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:04,168 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10163/ses-01 but raw image folder not found in PRESCHOOL-PS1477-10-1-20161025. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:04,168 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10163/ses-01 but raw image folder not found in PRESCHOOL-PS1477-10-1-20161025. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:04,168 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10163/ses-01 but raw image folder not found in PRESCHOOL-PS1477-10-1-20161025. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,526 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10165/ses-01 but raw image folder not found in PRESCHOOL-PS17_1575101-20171218. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,527 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10165/ses-01 but raw image folder not found in PRESCHOOL-PS17_1575101-20171218. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,527 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10165/ses-01 but raw image folder not found in PRESCHOOL-PS17_1575101-20171218. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,527 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10165/ses-01 but raw image folder not found in PRESCHOOL-PS17_1575101-20171218. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,527 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10165/ses-01 but raw image folder not found in PRESCHOOL-PS17_1575101-20171218. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,527 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10165/ses-01 but raw image folder not found in PRESCHOOL-PS17_1575101-20171218. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,529 - INFO - CL_DEV folder flagged, looking for CL_DEV_029-20180206 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:05,638 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-01 but raw image folder not found in CL_DEV_029-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,638 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-01 but raw image folder not found in CL_DEV_029-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,638 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-01 but raw image folder not found in CL_DEV_029-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,638 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-01 but raw image folder not found in CL_DEV_029-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,638 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10166/ses-01 but raw image folder not found in CL_DEV_029-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,639 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10166/ses-01 but raw image folder not found in CL_DEV_029-20180206. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,641 - INFO - CL_DEV folder flagged, looking for CL_DEV_033-20180801 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:05,757 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-02 but raw image folder not found in CL_DEV_033-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,757 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-02 but raw image folder not found in CL_DEV_033-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,757 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-02 but raw image folder not found in CL_DEV_033-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,757 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-02 but raw image folder not found in CL_DEV_033-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,757 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10166/ses-02 but raw image folder not found in CL_DEV_033-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,757 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10166/ses-02 but raw image folder not found in CL_DEV_033-20180801. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,759 - INFO - CL_DEV folder flagged, looking for CL_DEV_037-20181204 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:05,822 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-03 but raw image folder not found in CL_DEV_037-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,823 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-03 but raw image folder not found in CL_DEV_037-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,823 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-03 but raw image folder not found in CL_DEV_037-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,823 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-03 but raw image folder not found in CL_DEV_037-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,823 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10166/ses-03 but raw image folder not found in CL_DEV_037-20181204. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,824 - INFO - CL_DEV folder flagged, looking for CL_DEV_041-20190524 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:05,884 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-04 but raw image folder not found in CL_DEV_041-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,884 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-04 but raw image folder not found in CL_DEV_041-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,884 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-04 but raw image folder not found in CL_DEV_041-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,884 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-04 but raw image folder not found in CL_DEV_041-20190524. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:05,884 - INFO - CL_DEV folder flagged, looking for CL_DEV_044-20190812 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:06,017 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-05 but raw image folder not found in CL_DEV_044-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,017 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-05 but raw image folder not found in CL_DEV_044-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,017 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-05 but raw image folder not found in CL_DEV_044-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,018 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-05 but raw image folder not found in CL_DEV_044-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,018 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10166/ses-05 but raw image folder not found in CL_DEV_044-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,018 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10166/ses-05 but raw image folder not found in CL_DEV_044-20190812. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,018 - INFO - CL_DEV folder flagged, looking for CL_DEV_047-20191220 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:06,152 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-06 but raw image folder not found in CL_DEV_047-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,152 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-06 but raw image folder not found in CL_DEV_047-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,152 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-06 but raw image folder not found in CL_DEV_047-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,152 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-06 but raw image folder not found in CL_DEV_047-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,152 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10166/ses-06 but raw image folder not found in CL_DEV_047-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,152 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10166/ses-06 but raw image folder not found in CL_DEV_047-20191220. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,154 - INFO - CL_DEV folder flagged, looking for CL_DEV_049-20211126 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:06,300 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-07 but raw image folder not found in CL_DEV_049-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,300 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10166/ses-07 but raw image folder not found in CL_DEV_049-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,300 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-07 but raw image folder not found in CL_DEV_049-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,300 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10166/ses-07 but raw image folder not found in CL_DEV_049-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,301 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10166/ses-07 but raw image folder not found in CL_DEV_049-20211126. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,302 - INFO - CL_DEV folder flagged, looking for CL_DEV_052-20220617 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:06,453 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10166/ses-08 but raw image folder not found in CL_DEV_052-20220617. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:06,453 - ERROR - ASL raw image folder was found for CL_DEV_052-20220617, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10166/ses-08!
2026-04-17 09:34:06,455 - INFO - CL_DEV folder flagged, looking for CL_DEV_054-20221121 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:06,555 - INFO - CL_DEV folder flagged, looking for CL_DEV_057-20230519 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:06,709 - INFO - CL_DEV folder flagged, looking for CL_DEV_060-20230927 in /Volumes/Studies/DEVELOPMENT_ACH
2026-04-17 09:34:07,857 - ERROR - BIDS image found for T1 in /Volumes/BIDS/CL_Preschool/sub-10169/ses-02 but raw image folder not found in PRESCHOOL_PS19_042-20191108. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:07,857 - ERROR - BIDS image found for T2 in /Volumes/BIDS/CL_Preschool/sub-10169/ses-02 but raw image folder not found in PRESCHOOL_PS19_042-20191108. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:07,857 - ERROR - BIDS image found for DWI in /Volumes/BIDS/CL_Preschool/sub-10169/ses-02 but raw image folder not found in PRESCHOOL_PS19_042-20191108. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:07,857 - ERROR - BIDS image found for FMRI in /Volumes/BIDS/CL_Preschool/sub-10169/ses-02 but raw image folder not found in PRESCHOOL_PS19_042-20191108. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:07,857 - ERROR - BIDS image found for IHMT in /Volumes/BIDS/CL_Preschool/sub-10169/ses-02 but raw image folder not found in PRESCHOOL_PS19_042-20191108. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:07,857 - ERROR - BIDS image found for ASL in /Volumes/BIDS/CL_Preschool/sub-10169/ses-02 but raw image folder not found in PRESCHOOL_PS19_042-20191108. Check your code and modalities_dict['raw'] patterns!
2026-04-17 09:34:08,412 - ERROR - T2 raw image folder was found for PS18_1515-20180328, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10172/ses-01!
2026-04-17 09:34:14,848 - ERROR - T2 raw image folder was found for PS21_017-20210405, but no BIDS-formatted files were found at /Volumes/BIDS/CL_Preschool/sub-10188/ses-02!"""

log_lines = log_output.splitlines()

# ----------------------------
# Regex patterns
# ----------------------------

bids_pattern = re.compile(r'(sub-\d+)/(ses-\d+)')
raw_pattern = re.compile(r'([A-Za-z0-9_\-]*\d{8})')

modalities = ["T1", "T2", "T2star", "DWI", "FMRI", "IHMT", "QSM", "ASL", "MCDESPOT"]
modality_pattern = re.compile(r'\b(' + '|'.join(modalities) + r')\b')

# ----------------------------
# Parse logs
# ----------------------------

rows = []

for line in log_lines:

    if "CL_DEV folder flagged" in line:
        continue

    # BIDS
    bids_match = bids_pattern.search(line)
    sub = bids_match.group(1) if bids_match else None
    ses = bids_match.group(2) if bids_match else None

    # Raw folder
    raw_match = raw_pattern.search(line)
    raw = raw_match.group(1) if raw_match else None

    # Modality
    modality_match = modality_pattern.search(line)
    modality = modality_match.group(1) if modality_match else None

    # Error type
    if "raw image folder was found" in line:
        error = "Raw found, BIDS missing"
    elif "BIDS image found" in line:
        error = "BIDS found, raw missing"
    else:
        error = "Unknown"

    rows.append({
        "Subject": sub,
        "Session": ses,
        "Raw_folder": raw,
        "Modality": modality,
        "Error_type": error
    })

# ----------------------------
# Create DataFrame
# ----------------------------

df = pd.DataFrame(rows)

# ----------------------------
# Collapse modalities
# ----------------------------

group_cols = ["Subject", "Session", "Raw_folder", "Error_type"]

df_collapsed = (
    df.groupby(group_cols)["Modality"]
    .apply(lambda x: ", ".join(sorted(set(filter(None, x)))))
    .reset_index()
)

# Rename for clarity
df_collapsed = df_collapsed.rename(columns={"Modality": "Modalities"})

# ----------------------------
# Optional: sort for readability
# ----------------------------

df_collapsed = df_collapsed.sort_values(by=["Subject", "Session"])

# ----------------------------
# Save to Excel
# ----------------------------

desktop_path = Path.home() / "Desktop" / "bids_error_summary_errors-grouped.xlsx"
df_collapsed.to_excel(desktop_path, index=False)

print(f"Spreadsheet saved to: {desktop_path}")