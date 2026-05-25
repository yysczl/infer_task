import os
import sys
import json
from typing import List, Mapping
from enum import Enum

from transformers import AutoTokenizer

class ChatRole(Enum):
    HM = 0
    AI = 1
    
    @classmethod
    def get_role(cls, role_str):
        if role_str == 'assistant' or role_str == '[AI]':
            return cls.AI
        else:
            return cls.HM

class BaseFullPromptBuilder(object):

    def __init__(self, special_hint_prefix, special_hint_suffix) -> None:
        self.special_hint_prefix = special_hint_prefix
        self.special_hint_suffix = special_hint_suffix

    def stat_token_cnt(self, tokenizer:AutoTokenizer, s:str):
        input_ids = tokenizer.encode(s)
        return len(input_ids)

    def build_system_part(self, system:str):
        return system
    
    def build_predict_prefix(self, role:ChatRole, role_name:str, tokenizer:AutoTokenizer, is_last_prefix:bool=False):
        if role == ChatRole.AI:
            return f'\n[{role_name}]:' 
        else:
            if is_last_prefix:
                return f'\n{self.special_hint_prefix}[User]: {self.special_hint_suffix}'.rstrip()
            else:
                return '\n[User]:'
    
    def build_loss_suffix(self, role:ChatRole, content:str, role_name:str, tokenizer:AutoTokenizer):
        if role == ChatRole.AI:
            return f' {content}{tokenizer.eos_token}'
        else:
            return f' {content}'
    
    def build_normal_message(self, role:ChatRole, content:str, role_name:str, tokenizer:AutoTokenizer):
        return self.build_predict_prefix(role, role_name, tokenizer) + \
            self.build_loss_suffix(role, content, role_name, tokenizer)
    
    def _try_get_msg_content(self, msg_obj):
        if 'content' in msg_obj:
            return msg_obj['content']
        elif 'message' in msg_obj:
            return msg_obj['message']
        else:
            return None
    
    def concat_system_and_history(self, system, history, tokenizer:AutoTokenizer):
        return f'{system}{history}'

    def build_full_prompt(self, system:str, msg_list:List, tokenizer:AutoTokenizer, role_name:str,
                          input:str=None, max_input_token_cnt:int=3500, hint_mode:bool=False, fast_mode:bool=False):
        full_prompts = ''
        sum_token_cnt = 0
        # 拼接system部分
        full_prompts += self.build_system_part(system) 
        sum_token_cnt += self.stat_token_cnt(tokenizer, full_prompts)
        # 获取input，分input在消息历史记录中和不在历史记录中两种情况
        keep_msg_list = []
        if input == None:
            # print(msg_list[-1])
            last_role:ChatRole =  ChatRole.get_role(msg_list[-1]['role']) 
            if hint_mode:
                assert last_role == ChatRole.AI
            else:
                assert last_role == ChatRole.HM
            input = self._try_get_msg_content(msg_list[-1])
            assert type(input) == str
            keep_msg_list.append(msg_list[-1])
            msg_list = msg_list[:-1]
        # 接下来逆序拼接对话历史，从input部分开始
        # 拼接input
        history_list = []
        if hint_mode:
            history_list.append(self.build_predict_prefix(ChatRole.HM, role_name, tokenizer, is_last_prefix=True))
            history_list.append(self.build_normal_message(ChatRole.AI, input, role_name, tokenizer))
        else:
            history_list.append(self.build_predict_prefix(ChatRole.AI, role_name, tokenizer, is_last_prefix=True))
            history_list.append(self.build_normal_message(ChatRole.HM, input, role_name, tokenizer))
        for x in history_list:
            sum_token_cnt += self.stat_token_cnt(tokenizer, x)
        # 拼接其他对话历史 
        for msg_idx, msg in enumerate(reversed(msg_list)):
            role:ChatRole = ChatRole.get_role(msg['role'])
            content = self._try_get_msg_content(msg)
            add_part = self.build_normal_message(role, content, role_name, tokenizer)
            if fast_mode:
                history_list.append(add_part)
                sum_token_cnt += add_token_cnt
                keep_msg_list.append(msg)
            else:
                add_token_cnt = self.stat_token_cnt(tokenizer, add_part)
                if sum_token_cnt + add_token_cnt < max_input_token_cnt:
                    history_list.append(add_part)
                    sum_token_cnt += add_token_cnt
                    keep_msg_list.append(msg)
                else:
                    break
        # 得到完整prompts
        history_part = "".join(reversed(history_list))
        return self.concat_system_and_history(full_prompts, history_part, tokenizer), reversed(keep_msg_list)
    
    def get_stop_list(self, tokenizer):
        return [tokenizer.eos_token]
