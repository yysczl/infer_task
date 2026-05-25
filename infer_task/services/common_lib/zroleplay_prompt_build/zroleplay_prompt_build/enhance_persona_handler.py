import os
import sys
import json

import pandas as pd

current_dir = os.path.dirname(__file__)
detail_fname = os.path.join(current_dir, 'data', 'enhance_persona_detail.xlsx')

class EnhancePersonaHandler(object):

    def __init__(self):
        self.df = pd.read_excel(detail_fname)
        self.data_map = {}
        for row in self.df.values:
            persona_name = row[0]
            define_a = row[1].replace('&#10;', '\n')
            if type(row[2]) == str:
                define_b = row[2].replace('&#10;', '\n')
            else:
                define_b = ''
            self.data_map[persona_name] = [define_a, define_b]
    
    def get_extra_role_setting(self, persona_name, role_name, user_name):
        if not persona_name in self.data_map:
            return ''
        else:
            detail_info = self.data_map[persona_name]
            define_a = detail_info[0]
            define_b = detail_info[1]
            define_a = define_a.format(role_name=role_name, user=user_name)
            return f'{define_a}\n\n{define_b}\n\nBackground:\n'




