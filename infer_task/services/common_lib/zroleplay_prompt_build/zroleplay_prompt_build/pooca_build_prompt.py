from audioop import add
import json
import os
import re

from .build_prompt import PromptBuilder

base_dir = os.path.dirname(__file__)
prompts_templates_dir = os.path.join(base_dir, 'data', 'pooca_prompts_templates')

class PoocaPromptsManager(object):

    def __init__(self, base_dir=prompts_templates_dir):
        self.base_dir = base_dir
        self.prompts_templates = {}
        self._load_all_prompts()
    
    def _load_all_prompts(self):
        for file in os.listdir(self.base_dir):
            with open(os.path.join(self.base_dir, file), 'r') as f:
                self.prompts_templates[file] = f.read()
    
    def get_prompts_template(self, prompt_name:str, msg_type:int):
        base_name = f'{prompt_name}.prompt'
        if msg_type == 2:
            base_name = 'voice_' + base_name
        if base_name in self.prompts_templates:
            return self.prompts_templates[base_name]
        raise ValueError(f'prompt_name {prompt_name} not found')


class PoocaPromptBuilder(object):
    def __init__(self, prompts_name='0512_v1_online', max_input_token_cnt=7500):
        self.base_pb = PromptBuilder()
        self.prompts_name = prompts_name
        self.prompts_manager = PoocaPromptsManager()
        self.max_input_token_cnt = max_input_token_cnt

    def get_prompts(self, **kwargs):
        tokenizer = kwargs['tokenizer']
        messages = kwargs['messages'] # 标准格式, role: user/assistant, content: 消息内容
        character_id = kwargs['character_id'] # 角色, xiaolv/xiaohuang/xiaozi/xx
        role_name = kwargs['role_name']
        msg_type = kwargs['type'] # 消息类型, 1: 文本, 2: 语音
        vars = kwargs['vars'] # 填充变量
        format_version = kwargs['format_version']

        system_prompt = self.prompts_manager.get_prompts_template(character_id, msg_type)
        for key, val in vars.items():
            if re.match(r'^\{.*\}$', key):
                system_prompt = system_prompt.replace(key, val)

        prompt, _ = self.base_pb.get_prompt_with_system(
            role_name=role_name,
            system=system_prompt,
            messages=messages,
            tokenizer=tokenizer,
            format_version=format_version,
            need_latest_msg_list=True,
            max_input_token_cnt=self.max_input_token_cnt,
            hint_mode=False
        )
        return prompt

