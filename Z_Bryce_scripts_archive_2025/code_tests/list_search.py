import re

folders_converted_list = ['1002-A-PDCP21_012-20210221','10069-A-PDCP23_024-20230204','10192-A-PDCP21_007-20210123','10249-A-PDCP21_008-20210123','10257-A-PDCP20_054-20201219','10257-a-PDCP23_044-20230317','1048-A-PDC20_036-20201108','1048-A-PDCP23_019-20230121','10501-A-PDCP23_069-20230421']

data_match = [['PDCP23_024'], ['20230204']] # matches second element in list
data_no_match = [['PDCP27_999'], ['20300202']] # no match in list

matches = all(x in folders_converted_list for x in data_match)
