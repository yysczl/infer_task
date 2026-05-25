#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import re
import json
from copy import deepcopy
from collections import defaultdict
from enum import Enum
from typing import List, Mapping
from transformers import AutoTokenizer

from .templates import *
from .length_control import SystemLengthController
from .base_full_prompt_builder import BaseFullPromptBuilder
from .qwen3_full_prompt_builder import Qwen3FullPromptBuilder
from .qwen3_base_full_prompt_builder import Qwen3BaseFullPromptBuilder
from .qwen3_base2_full_prompt_builder import Qwen3Base2FullPromptBuilder
from .build_prompt import PromptBuilder
from .base_full_prompt_builder import ChatRole

slc = SystemLengthController()
pat = re.compile(r'\{[^{}]*?\}', re.S)


class CrushiePromptBuilder(PromptBuilder):
    def __init__(self, prompt_name='new_5', max_input_token_cnt=15*1024, max_memory_token_cnt=7*1024, history_space_token_cnt=4*1024, events_max_words=-1) -> None:
        super().__init__()
        self.templates = {
            'crushie-250624-single-round': Crushie250624SingleRound(),
            'crushie-250626-session': Crushie250626Session(prompts_name=prompt_name),
            'div_system-250325-crushie': DivSystem250325Crushie(),
            'div_system-250325-crushie-style-novel': DivSystem250325CrushieStyleNovel(),
            'div_system-250325-crushie-style-passion': DivSystem250325CrushieStylePassion(),
            'div_system-250325-crushie-events': DivSystem250325CrushieEvents(),
            'div_system-251104-crushie-poly': DivSystem251104CrushiePoly(),
            'div_system-250325-crushie-emoji': DivSystem250325CrushieEmoji(),
            'div_system-260120-crushie-events_summary': DivSystem260120CrushieEventsSummary(),
            'div_system-260126-crushie-emoji': DivSystem260126CrushieEmoji(),
            'div_system-260306-crushie-events': DivSystem260306CrushieEvents(),
            'div_system-260309-crushie_status_bar': DivSystem250309CrushieStatusBar(),
        }
        self.apply_single_round_map = {
            'crushie-250624-single-round': True,
            'crushie-250626-session': False,
            'div_system-250325-crushie': False,
            'div_system-250325-crushie-style-novel': False,
            'div_system-250325-crushie-events': False,
            'div_system-251104-crushie-poly': False,
            'div_system-250325-crushie-emoji': False,
            'div_system-260120-crushie-events_summary': False,
            'div_system-260126-crushie-emoji': False,
            'div_system-260306-crushie-events': False,
            'div_system-260309-crushie_status_bar': False,
        }
        self.format_version_to_builder_class = {
            'default': Qwen3FullPromptBuilder,
            'qwen3_base2': Qwen3Base2FullPromptBuilder,
            'base': BaseFullPromptBuilder,
            'qwen3base': Qwen3BaseFullPromptBuilder,
        }
        self.max_input_token_cnt = max_input_token_cnt
        self.max_memory_token_cnt = max_memory_token_cnt
        self.history_space_token_cnt = history_space_token_cnt
        self.events_max_words = events_max_words

    def check_no_placeholder(self, prompt):
        # 检查prompt中是否包含“{{.*}}”格式的占位符字段，如果包含，则raise报错，并指出占位符字段
        key_search = re.search(r'\{\{\..*?\}\}', prompt)
        if key_search:
            raise ValueError(f'prompt中包含占位符字段，请检查：{key_search.group()}')
        else:
            return True
    def replace_placeholder(self, system, key, value):
        if '{{.'+key+'}}' in system:
            return system.replace('{{.'+key+'}}', value)
        else:
            print(f"Caution: {key} not found in template")
            return system
        

    def modify_args(self, **kwargs):
        # 检查数据按照预定格式进行
        args_list_str_required = ['name', 'age', 'language', 'tokenizer']
        args_list_str_optional = ['personality', 'example', 'sensitive', 'narrative', 'user_name', 'job', 'status_bar_event']
        args_list_list = ['memory', 'notes', 'events']
        # 对background字段进行检查，如果没有background，但是有basic_setting, 则将basic_setting赋值给background，都没有则报错
        if 'background' not in kwargs and 'basic_setting' not in kwargs:
            raise ValueError("Error: background or basic_setting is required")
        if 'background' not in kwargs or kwargs['background'] == '':
            kwargs['background'] = kwargs['basic_setting']
        # 对age进行修正，如果为int或float，则转换为字符串
        if 'age' in kwargs and isinstance(kwargs['age'], (int, float)):
            kwargs['age'] = str(kwargs['age'])
        # 对于必填字段，如果缺失，则抛出异常
        for arg_key in args_list_str_required:
            if isinstance(kwargs[arg_key], (int, float)):
                kwargs[arg_key] = str(kwargs[arg_key])
            if arg_key not in kwargs or kwargs[arg_key] in ('null', 'nan', ''):
                raise ValueError(f"Error: {arg_key} is required: [{kwargs[arg_key]}]")
        # 对于可选字段，如果缺失，则赋值为空字符串
        for arg_key in args_list_str_optional:
            if arg_key not in kwargs or isinstance(kwargs[arg_key], (int, float)) or kwargs[arg_key] in ('null', 'nan', ''):
                kwargs[arg_key] = ''
        # 对于列表字段，如果缺失，则赋值为空列表
        for arg_key in args_list_list:
            if arg_key not in kwargs:
                raise ValueError(f"Error: {arg_key} is required: [{kwargs[arg_key]}]")
            if isinstance(kwargs[arg_key], list):
                kwargs[arg_key] = '\n'.join(kwargs[arg_key]).strip()
        
        # 对events，默认不生效（-1），如果传入大于0的值，则限制字数为该值
        if 'events' in kwargs and kwargs['events'] != '':
            if isinstance(kwargs['events'], list):
                kwargs['events'] = '\n'.join(kwargs['events']).strip()
            events_max_words = kwargs.get('events_max_words', self.events_max_words) 
            if not isinstance(events_max_words, int):
                try:
                    events_max_words = int(events_max_words)
                except:
                    events_max_words = 0
            if len(kwargs['events']) > events_max_words:
                kwargs['events'] = kwargs['events'][:events_max_words]
        
        # 状态栏默认转换为字符串
        if 'status_bar_event' in kwargs and kwargs['status_bar_event'] != '':
            if isinstance(kwargs['status_bar_event'], list):
                kwargs['status_bar_event'] = '\n'.join(kwargs['status_bar_event']).strip()
            elif not isinstance(kwargs['status_bar_event'], str):
                kwargs['status_bar_event'] = str(kwargs['status_bar_event'])

        # 字段缺省设置
        if 'system_version' not in kwargs:
            kwargs['system_version'] = 'div_system-250325-crushie'
        if 'tokenizer' not in kwargs:
            kwargs['tokenizer'] = self.tokenizer
        if 'format_version' not in kwargs:
            kwargs['format_version'] = 'default'
        if 'user_name' not in kwargs or kwargs['user_name'] == '':
            kwargs['user_name'] = '{nickname}'

        # 对user_gender字段进行适配，原接口只有gender字段，代表用户性别，新接口同时有user_gender和char_gender字段，代表用户性别和角色性别
        if 'user_gender' not in kwargs:
            if 'gender' in kwargs:
                kwargs['user_gender'] = kwargs['gender']
            else:
                kwargs['user_gender'] = 'not_set'
        if kwargs['user_gender'] not in ['not_set', 'male', 'female', 'non-binary']:
            kwargs['user_gender'] = 'not_set'
        if 'char_gender' not in kwargs or kwargs['char_gender'] == '':
            kwargs['char_gender'] = 'not_set'
        if kwargs['char_gender'] not in ['not_set', 'male', 'female', 'non-binary']:
            kwargs['char_gender'] = 'not_set'
        return kwargs

    def build_infos(self, **kwargs):
        info_dict = {
            'name': kwargs['name'],
            'age': kwargs['age'],
            'job': kwargs['job'],
            'background': kwargs['background'],
            'narrative': kwargs['narrative'],
            'personality': kwargs['personality'],
            'language': kwargs['language'],
            'example': kwargs['example'],
            'sensitive': kwargs['sensitive'],
            'events': kwargs['events'],
            'memory': kwargs['memory'],
            'notes': kwargs['notes'],
            'user_name': kwargs['user_name'],
            'user_gender': kwargs['user_gender'],
            'char_gender': kwargs['char_gender'],
            'status_bar_event': kwargs['status_bar_event'],
        }
        # 检查info_dict中全部是string类型
        for key, value in info_dict.items():
            if not isinstance(value, str):
                raise ValueError(f"Error: {key} must be a string")
        
            
        return info_dict, info_dict['name']

    def get_system(self, **kwargs):
        info_dict, role_name = self.build_infos(**kwargs)
        info_dict_without_memory = deepcopy(info_dict)
        info_dict_without_memory['memory'] = ''
        system_without_memory = self.templates[kwargs['system_version']].build_system(**info_dict_without_memory)
        # if 'use_events_summary' in kwargs:
        #     if kwargs['use_events_summary']:
        #         system_without_memory = self.templates['div_system-260120-crushie-events_summary'].build_system(**info_dict_without_memory)
        #     else:
        #         system_without_memory = self.templates[kwargs['system_version']].build_system(**info_dict_without_memory)
        # else:
        #     system_without_memory = self.templates[kwargs['system_version']].build_system(**info_dict_without_memory)

        system_without_memory_token_count = len(kwargs['tokenizer'].encode(system_without_memory))


        # memory长度处理限制，逆序遍历memory，如果总长度超过max_memory_token_cnt，则舍弃开头的memory
        if 'memory' in info_dict and info_dict['memory'] != '':
            if isinstance(info_dict['memory'], list):
                memory_list = info_dict['memory']
            else:
                memory_list = info_dict['memory'].split('\n')
            memory_token_count = 0
            memory_idx = len(memory_list)
            while memory_idx > 0:
                memory = memory_list[memory_idx-1]
                memory_token_count += len(kwargs['tokenizer'].encode(memory))
                # 判断逻辑：memory长度超过max_memory_token_cnt，或者system_without_memory_token_count + memory_token_count > max_input_token_cnt-history_space_token_cnt，则舍弃开头的memory
                if memory_token_count > self.max_memory_token_cnt:
                    break
                if system_without_memory_token_count + memory_token_count > self.max_input_token_cnt-self.history_space_token_cnt:
                    break   
                memory_idx -= 1
            
            if memory_idx == len(memory_list):
                memory_list = []
            else:
                memory_list = memory_list[memory_idx:]
            info_dict['memory'] = '\n'.join(memory_list)
        system = self.templates[kwargs['system_version']].build_system(**info_dict)
        system = system.replace('\\x0a', '\n').replace('\x0a', '\n').replace('\\n', '\n').strip()
        # if 'use_events_summary' in kwargs:
        #     if kwargs['use_events_summary']:
        #         system = self.templates['div_system-260120-crushie-events_summary'].build_system(**info_dict_without_memory)
        #         system = system.replace('\\x0a', '\n').replace('\x0a', '\n').replace('\\n', '\n').strip()
        #     else:
        #         system = self.templates[kwargs['system_version']].build_system(**info_dict)
        #         system = system.replace('\\x0a', '\n').replace('\x0a', '\n').replace('\\n', '\n').strip()
        # else:
        #     system = self.templates[kwargs['system_version']].build_system(**info_dict)
        #     system = system.replace('\\x0a', '\n').replace('\x0a', '\n').replace('\\n', '\n').strip()
        return role_name, system


    def get_prompts(self, **kwargs):
        kwargs = self.modify_args(**kwargs)
        role_name, system = self.get_system(**kwargs)  # 拼接 system
        if kwargs.get('is_continuing_generation', False):   # 如果是继续生成
            assert ChatRole.get_role(kwargs['messages'][-1]['role']) == ChatRole.AI, f"Error: 继续生成模式下，最后一条消息必须是AI角色，当前角色: {kwargs['messages'][-1]['role']}"
            msg_list = kwargs['messages'][:-1]
            max_input_token_cnt = self.max_input_token_cnt - len(kwargs['tokenizer'].encode(kwargs['messages'][-1]['content'])) - 500 # 额外预留500tokens的buffer
        else:
            msg_list = kwargs['messages']
            max_input_token_cnt = self.max_input_token_cnt
        language = kwargs['language']
        
        if self.apply_single_round_map[kwargs['system_version']]:
            # 旧的模型，按照单轮进行推理，将message_list中的内容拼接成一个字符串，以histroy字段传入
            history_str = ""
            for msg in msg_list:
                role:ChatRole = ChatRole.get_role(msg['role'])
                if role == ChatRole.AI:
                    history_str += f"{role_name.strip()}:{msg['content'].strip()}\n"
                else:
                    history_str += "{nickname}" + f":{msg['content'].strip()}\n"

            history_str = history_str.strip()
            system = self.replace_placeholder(system, 'history', history_str)
            full_prompt = f'<|im_start|>user\n{system}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n'
        else:
            # 新的模型，按照session进行多轮拼接，复用poly此前的模式
            for msg in msg_list:
                role:ChatRole = ChatRole.get_role(msg['role'])
                if role == ChatRole.AI:
                    if language == 'Traditional Chinese (Taiwan)':
                        content = self._try_get_msg_content(msg)
                        msg['content'] = re.sub(r'\s*(?:修長的|修长的|修長地|修长地|修長|修长|complex)\s*', '', content, flags=re.IGNORECASE)
            full_prompt_builder:BaseFullPromptBuilder = self.get_full_prompt_builder(kwargs['format_version'], special_hint_prefix=None, special_hint_suffix=None)
            full_prompt, keep_msg_list = full_prompt_builder.build_full_prompt(
                system=system,
                msg_list=msg_list,
                tokenizer=kwargs['tokenizer'],
                role_name=role_name,
                hint_mode=False,
                max_input_token_cnt=max_input_token_cnt
            )
        check_placeholder = self.check_no_placeholder(full_prompt)
        if not check_placeholder:
            raise ValueError(f"Error: full_prompt中包含占位符字段，请检查: [{check_placeholder}] [{full_prompt}]")
        if kwargs.get('is_continuing_generation', False):
            full_prompt =  full_prompt+ " " + kwargs['messages'][-1]['content']
        return full_prompt
    

    def get_full_prompt_builder(self, format_version='default', special_hint_prefix='', special_hint_suffix='') -> BaseFullPromptBuilder:
        if format_version in self.format_version_to_builder_class:
            return self.format_version_to_builder_class[format_version](special_hint_prefix, special_hint_suffix)
        else:
            return self.format_version_to_builder_class['default'](special_hint_prefix, special_hint_suffix)

    def _try_get_msg_content(self, msg_obj):
        if 'content' in msg_obj:
            return msg_obj['content']
        elif 'message' in msg_obj:
            return msg_obj['message']
        else:
            return None    
