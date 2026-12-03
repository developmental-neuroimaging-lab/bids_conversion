import re

folder_list = ['1002-A-PDCP21_012-20210221','10069-A-PDCP23_024-20230204','10192-A-PDCP21_007-20210123','10249-A-PDCP21_008-20210123']

regex_study_code = re.compile(r'([a-zA-Z]*\d{2}_\d{3})')
regex_scan_date = re.compile(r'(\d{8})')
regex_folder_tags = re.compile((f'{regex_study_code}|{regex_scan_date}'))

for folder in folder_list:

    print(folder)

    matches = regex_folder_tags.findall(folder)
    print(f'Matches are {matches}')

    id_match = regex_study_code.findall(folder)
    print(f'Study ID matches are {id_match}')
    date_match = regex_scan_date.findall(folder)
    print(f'Date matches are {date_match}')

