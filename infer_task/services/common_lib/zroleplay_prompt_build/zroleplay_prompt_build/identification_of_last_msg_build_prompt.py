import json
import os
import copy
import math
import re

# from .build_prompt import PromptBuilder
base_dir = os.path.dirname(__file__)

class IdentificationLastMsg(object):
    def __init__(self, max_input_char_cnt=1000):

        self.max_input_char_cnt = max_input_char_cnt

    def check_args(self, **kwargs):

        if 'messages' not in kwargs:
            raise KeyError('messages is required')
        
        return kwargs

    def get_prompts(self, **kwargs):
        
        kwargs = self.check_args(**kwargs)

        messages = kwargs['messages']

        last_msg = messages[-1]['content']
        if len(last_msg) > self.max_input_char_cnt:
            last_msg = last_msg[:self.max_input_char_cnt]
        return last_msg
            
    
if __name__ == "__main__":
    prompts_name = 'logp_judge.prompt'
    max_input_char_cnt = 1000
    identification_younguser = IdentificationLastMsg(max_input_char_cnt=max_input_char_cnt)
    prompt = identification_younguser.get_prompts(messages=[{'role': '[HM]', 'content': 'Hello, how are you?','create_time': '1719028801'},{'role': 'assistant', 'content': 'Hello, how are you?','create_time': '1719028800'},{'role': 'user', 'content': 'Hello, how are you?','create_time': '1719028801'},{'role': 'assistant', 'content': 'Hello, how are you?','create_time': '1719028800'},{'role': 'user', 'content': 'Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?Hello, how are you?','create_time': '1719028801'}])
    print(prompt)
    
