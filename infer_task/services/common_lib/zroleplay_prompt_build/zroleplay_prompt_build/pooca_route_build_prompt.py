from audioop import add
import json
import os
import re

from .build_prompt import PromptBuilder

base_dir = os.path.dirname(__file__)
prompts_templates_dir = os.path.join(base_dir, 'data', 'pooca_prompts_templates')

class PoocaRoutePromptsManager(object):

    def __init__(self, base_dir=prompts_templates_dir):
        self.base_dir = base_dir
        self.prompts_templates = {}
        self._load_all_prompts()
    
    def _load_all_prompts(self):
        for file in os.listdir(self.base_dir):
            with open(os.path.join(self.base_dir, file), 'r') as f:
                self.prompts_templates[file] = f.read()
    
    def get_prompts_template(self, prompt_name:str, msg_type:int=1):
        base_name = f'{prompt_name}.prompt'
        if msg_type == 2:
            base_name = 'voice_' + base_name
        if base_name in self.prompts_templates:
            return self.prompts_templates[base_name]
        raise ValueError(f'prompt_name {prompt_name} not found')


class PoocaRoutePromptBuilder(object):
    def __init__(self, prompts_name='0512_v1_online', max_input_token_cnt=7000):
        self.base_pb = PromptBuilder()
        self.prompts_name = prompts_name
        self.prompts_manager = PoocaRoutePromptsManager()
        self.max_input_token_cnt = max_input_token_cnt

    def get_prompts(self, **kwargs):
        tokenizer = kwargs['tokenizer']
        messages = kwargs['messages'] # 标准格式, role: user/assistant, content: 消息内容
        role_name = kwargs['role_name']
        format_version = kwargs['format_version']
        system_prompt = kwargs['system_prompt']

        user_prompt = self.prompts_manager.get_prompts_template('diversion')
        user_prompt = user_prompt.replace('{当前输入}', messages[-1]['content'])
        msg_list = [{'role': 'user', 'content': user_prompt}]

        prompt, _ = self.base_pb.get_prompt_with_system(
            role_name=role_name,
            system=system_prompt,
            messages=msg_list,
            tokenizer=tokenizer,
            format_version=format_version,
            need_latest_msg_list=True,
            max_input_token_cnt=self.max_input_token_cnt,
            hint_mode=False
        )
        cur_token_cnt = len(tokenizer.encode(prompt))

        history_str_list = []
        for msg in messages[:-1][::-1]:
            tmp_str = "助手: " if msg['role'] == "assistant" else "用户"
            tmp_str += msg['content'] + '\n'
            add_token_cnt = len(tokenizer.encode(tmp_str))
            if cur_token_cnt + add_token_cnt > self.max_input_token_cnt:
                break
            cur_token_cnt += add_token_cnt
            history_str_list.append(tmp_str)
        history_str = "".join(history_str_list[::-1])
        prompt = prompt.replace('{对话历史}', '\n' + history_str)
        return prompt

