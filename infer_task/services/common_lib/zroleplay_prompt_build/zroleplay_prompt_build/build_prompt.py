#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import re
import json
from collections import defaultdict
from enum import Enum

from .templates import *
from .length_control import SystemLengthController
from .length_control_explict_chat import SystemLengthControllerExplict
from .base_full_prompt_builder import BaseFullPromptBuilder
from .llama3_full_prompt_builder import Llama3FullPromptBuilder
from .llama3_origin_full_prompt_builder import Llama3OriginFullPromptBuilder
from .add_bos_full_prompt_builder import AddBosFullPromptBuilder
from .m26_history_full_prompt_builder import M26HistoryFullPromptBuilder
from .use_add_eos_full_prompt_builder import UserAddEosFullPromptBuilder
from .user_full_prompt_builder import UserFullPromptBuilder
from .qwen3_full_prompt_builder import Qwen3FullPromptBuilder
from .qwen3_base_full_prompt_builder import Qwen3BaseFullPromptBuilder
from .qwen3_base2_full_prompt_builder import Qwen3Base2FullPromptBuilder
from .gpt_oss_full_prompt_builder import GptOssFullPromptBuilder
from .seed_oss_full_prompt_builder import SeedOssFullPromptBuilder

slc = SystemLengthController()
slc_explict = SystemLengthControllerExplict()

pat = re.compile(r'\{[^{}]*?\}', re.S)

# 251128 chq-更新: 增加泰语tha支持，后端给泰语的编号为17，目前17为荷兰语。故将17给泰语，荷兰语暂时没用，后移到22。修改阿拉伯语编码，后端给阿拉伯语编号为18。将Danish后移。
# lang_id2str = {1: 'French', 2: 'German', 3: 'Spanish', 4: 'Chinese', 5: 'English', 6: 'Philippine', 7: 'Italian', 8: 'Portuguese', 9: 'Malay', 10: 'Indonesian', 11: 'Vietnamese', 12: 'Japanese', 13: 'Traditional Chinese', 14: 'Russian', 15: "Korean", 16: "Turkish", 17: "Dutch", 18: "Danish", 19: "Norwegian", 20: "Swedish", 21: "Arabic"}

lang_id2str = {1: 'French', 2: 'German', 3: 'Spanish', 4: 'Chinese', 5: 'English', 6: 'Philippine', 7: 'Italian', 8: 'Portuguese', 9: 'Malay', 10: 'Indonesian', 11: 'Vietnamese', 12: 'Japanese', 13: 'Traditional Chinese', 14: 'Russian', 15: "Korean", 16: "Turkish", 17: "Thai", 18: "Arabic", 19: "Norwegian", 20: "Swedish", 21: "Danish", 22: "Dutch"}
class LineBreakProcessMode(str, Enum):
    HISTORY = 'history'
    KEEP = 'keep'
    TO_SINGLE_SPACE = "to_single_space" # 多对一
    TO_MULTIPLE_SPACE = 'to_multiple_space' # 一对一

class PromptBuilder(object):
    ZROLE = 'zrole'
    LLAMA3CHAT = 'llama3chat'
    def __init__(self) -> None:
        self.templates = {
            'spe_system-0111': SpeSystem0111(),
            'spe_system-0218': SpeSystem0218(),
            'min_system-0220': MinSystem0220(),
            'zlm_system-0226': ZlmSystem0226(),
            'spe_system-0327': SpeSystem0218(),
            'div_system-0328': DivSystem0328(),
            'emo_system-0401': EmoSystem0401(),
            'cal_system-0411': CalSystem0411(),
            'hint_system-0425': HintSystem0425(),
            'div_system-0510': DivSystem0510(),
            'div_system-0510-bos': DivSystem0510(),
            'div_system-0510-llama3chat': DivSystem0510(),
            'div_system-0606-call': DivSystem0606Call(),
            'div_system-0624': DivSystem0624(),
            'div_system-0722-style': DivSystem0722Style(),
            'div_system-0722-style-crushon': DivSystem0722StyleCrushOn(),
            'div_system-0722-style-c': DivSystem0722StyleC(),
            'div_system-250325-style': DivSystem250325Style(),
            'div_system-0408-refuse': DivSystem0408Refuse(),
            'div_system-0408-refuse-spark': DivSystem0408RefuseSpark(),
            'div_system_20250423_capture_claude_short_style': DivSystem20250423CaptureClaudeShortStyle(),
            'div_system-250325-style-passion': DivSystem250325StylePassion(),
            'div_system-250325-style-novel': DivSystem250325StyleNovel(),
            'div_system-250728-cut': DivSystem250728Cut(),
            'div_system-0813-multi': DivSystem250813Multi(),
            'div_system-250811-nocall': DivSystem250811NoCall(),
            'div_system-250812-user': DivSystem250812User(),
            'div_system-250824-inspiration': DivSystem250824Inspiration(),
            'div_system-250926-inspiration': DivSystem250926Inspiration()
        }
        self.add_eos = {
            'spe_system-0111': False,
            'spe_system-0218': False,
            'min_system-0220': False,
            'zlm_system-0226': False,
            'spe_system-0327': True,
            'div_system-0328': True,
            'emo_system-0401': True,
            'cal_system-0411': True,
            'hint_system-0425': True,
            'div_system-0510': True,
            'div_system-0510-bos': True,
            'div_system-0510-llama3chat': True,
            'div_system-0606-call': True,
            'div_system-0624': True,
        }
        self.add_bos = {
            'div_system-0510-bos': True,
        }
        self.few_shot_strip = {
            'spe_system-0327': False
        }
        self.chat_template_mod = {
            'div_system-0510-llama3chat': 'llama3chat'
        }
        self.format_version_to_builder_class = {
            'default': BaseFullPromptBuilder,
            'llama3chat': Llama3FullPromptBuilder,
            'llama3chat_origin': Llama3OriginFullPromptBuilder,
            'zrole_add_bos': AddBosFullPromptBuilder,
            'user_add_eos': UserAddEosFullPromptBuilder,
            'm26_history': M26HistoryFullPromptBuilder,
            'user': UserFullPromptBuilder,
            'qwen3': Qwen3FullPromptBuilder,
            'qwen3_base': Qwen3BaseFullPromptBuilder,
            'qwen3_base2': Qwen3Base2FullPromptBuilder,
            'gpt_oss': GptOssFullPromptBuilder,
            'seed_oss': SeedOssFullPromptBuilder,
        }


    def check_args(self, **kwargs):
        if 'scene_name' not in kwargs:
            raise KeyError('缺失必需参数 `scene_name`')
        if 'user_name' not in kwargs:
            raise KeyError('缺失必需参数 `user_name`')
        if 'brief' not in kwargs:
            raise KeyError('缺失必需参数 `brief`')
        if 'system_role' not in kwargs:
            raise KeyError('缺失必需参数 `system_role`')
        if 'conversation_example' not in kwargs:
            raise KeyError('缺失必需参数 `conversation_example`')
        if 'greeting' not in kwargs:
            raise KeyError('缺失必需参数 `greeting`')
        if 'language' not in kwargs:
            raise KeyError('缺失必需参数 `language`')
        if 'mod_name' not in kwargs:
            raise KeyError('缺失必需参数 `mod_name`')
        if 'user_name_m' not in kwargs:
            raise KeyError('缺失必需参数 `user_name_m`')
        if 'brief_m' not in kwargs:
            raise KeyError('缺失必需参数 `brief_m`')
        if 'time_space_m' not in kwargs:
            raise KeyError('缺失必需参数 `time_space_m`')
        if 'system_role_m' not in kwargs:
            raise KeyError('缺失必需参数 `system_role_m`')
        if 'prologue' not in kwargs:
            raise KeyError('缺失必需参数 `prologue`')
        if 'action' not in kwargs:
            raise KeyError('缺失必需参数 `action`')

        if 'character_settings' not in kwargs:
            raise KeyError('缺失必需参数 `character_settings`')
        if 'user_settings' not in kwargs:
            raise KeyError('缺失必需参数 `user_settings`')

        if 'system_version' not in kwargs:
            raise KeyError('缺失必需参数 `system_version`')
        if 'messages' not in kwargs:
            raise KeyError('缺失必需参数 `messages`')
        if 'tokenizer' not in kwargs:
            raise KeyError('缺失必需参数 `tokenizer`')

        if kwargs['language'] not in lang_id2str.keys():
            raise ValueError('language id 超出范围 (1-14)')

    def modify_args(self, **kwargs):
        role_name = kwargs['scene_name']
        if 'mod_name' in kwargs and kwargs['mod_name'] not in ('nan', ''):
            role_name = kwargs['mod_name']
        user_name = kwargs['user_name']
        if 'user_name_m' in kwargs and kwargs['user_name_m'] not in ('nan', ''):
            user_name = kwargs['user_name_m']
        if 'memory_name' in kwargs and kwargs['memory_name'] not in ('nan', ''):
            user_name = kwargs['memory_name']

        args_list = [
            'brief',
            'system_role',
            'greeting',
            'brief_m',
            'time_space_m',
            'system_role_m',
            'character_settings',
            'user_settings'
        ]
        for arg_key in args_list:
            if arg_key in kwargs:
                content = kwargs[arg_key]
                blanks = pat.findall(content)
                for blank in blanks:
                    if len(blank) >= 20:
                        continue
                    if 'char' in blank.lower():
                        content = content.replace(blank, role_name)
                    elif 'user' in blank.lower():
                        content = content.replace(blank, user_name)

                content = content.replace('SYSTEM', role_name)
                content = content.replace('USER', user_name)
                content = content.replace('{' + role_name + '}', role_name)
                content = content.replace('{' + user_name + '}', user_name)

                content = content.replace('{', '[ZRolePlayLeft]')
                content = content.replace('}', '[ZRolePlayRight]')

                kwargs[arg_key] = content
        return kwargs

    def build_few_shot(self, role_name, conversation_example, line_process_mode:LineBreakProcessMode):
        few_shot = ''
        if len(conversation_example) > 0:
            if line_process_mode != LineBreakProcessMode.HISTORY:
                conversation_example = conversation_example.replace("{{user}}:", "[{user}]:").replace("{{char}}:", "[{char}]:")
                conversation_example = conversation_example.replace("{{user}}", "{user}").replace("{{char}}", "{char}")
            blanks = pat.findall(conversation_example)
            for blank in blanks:
                if 'char' in blank.lower():
                    conversation_example = conversation_example.replace(blank, f'\n[{role_name}]')
                elif 'user' in blank.lower():
                    conversation_example = conversation_example.replace(blank, '\n[User]')

            conversation_example = conversation_example.replace('USER', '\n[User]')
            conversation_example = conversation_example.replace('SYSTEM', f'\n[{role_name}]')
            conversation_example = conversation_example.replace('{[' + role_name + ']}', role_name)
            conversation_example = conversation_example.replace('{[User]}', '[User]')

            conversation_example = conversation_example.replace('{', '[ZRolePlayLeft]')
            conversation_example = conversation_example.replace('}', '[ZRolePlayRight]')

            few_shot = conversation_example

        return few_shot

    def build_greeting(self, prologue, role_name, content):
        try:
            messages = []
            prologue = json.loads(prologue)
            ai_prologue = prologue['aiPrologue']
            greeting = f'[{role_name}]: {ai_prologue}\n'
            messages.append({'role': '[AI]', 'message': ai_prologue, 'type': 'greeting'})
            if isinstance(prologue['dialogue'], list):
                for item in prologue['dialogue']:
                    hm_text = item['user']
                    messages.append({'role': '[HM]', 'message': hm_text, 'type': 'greeting'})
                    greeting += f'[User]: {hm_text}\n'
                    ai_text = item['ai']
                    messages.append({'role': '[AI]', 'message': ai_text, 'type': 'greeting'})
                    greeting = f'[{role_name}]: {ai_text}\n'
            return greeting, messages
        except Exception as e:
            return f'[{role_name}]: {content}\n', [{'role': '[AI]', 'message': content, 'type': 'greeting'}]

    def restore_system(self, system):
        system = system.replace('[ZRolePlayLeft]', '{')
        system = system.replace('[ZRolePlayRight]', '}')
        return system

    def select_role_env(self, **kwargs):
        env = 'normal'
        role_name = kwargs['scene_name']
        user_name = kwargs['user_name']
        if kwargs.get('memory_name', '') not in ('nan', ''):
            user_name = kwargs['memory_name']
            env = 'memory'
        if kwargs['mod_name'] not in ('nan', ''):
            role_name = kwargs['mod_name']
            user_name = kwargs['user_name']
            if kwargs['user_name_m'] not in ('nan', ''):
                user_name = kwargs['user_name_m']
            env = 'mod'
        return role_name, user_name, env

    def _judge_json(self, text=None):
        if isinstance(text, list):
            return text, True
        try:
            js_obj = json.loads(text.strip("\n \t"))
            assert isinstance(js_obj, list)
            return js_obj, True
        except Exception as error:
            return text, False

    def build_infos(self, **kwargs):
        kwargs = self.modify_args(**kwargs)
        role_name, user_name, env = self.select_role_env(**kwargs)
        language = lang_id2str[kwargs['language']]

        line_break_mode = kwargs.get('line_break_mode', LineBreakProcessMode.HISTORY)
        system_role = kwargs['system_role']
        description = kwargs['system_role']
        brief = kwargs['brief']
        brief_m = kwargs['brief_m']
        time_space_m = kwargs['time_space_m']
        system_role_m = kwargs['system_role_m']

        if system_role_m not in ('nan', ''):
            description += system_role_m
        else:
            if brief_m not in ('nan', ''):
                description += brief_m

        sex = kwargs.get('sex', '')
        personality = kwargs.get('personality', '')
        character_settings = kwargs['character_settings']
        user_settings = kwargs['user_settings']

        conversation_example = kwargs['conversation_example']
        few_shot = self.build_few_shot(role_name, conversation_example, line_break_mode)

        greeting = kwargs['greeting'].replace('\\x0a', '\n').replace('\x0a', '\n')
        if line_break_mode == LineBreakProcessMode.KEEP:
            pass
        elif line_break_mode == LineBreakProcessMode.TO_SINGLE_SPACE:
            greeting = re.sub("\s+", " ", greeting)
        elif line_break_mode == LineBreakProcessMode.TO_MULTIPLE_SPACE:
            greeting = greeting.replace('\n', ' ')
        else:
            greeting = greeting.replace('\n', ' ')
        prologue = kwargs['prologue']
        greeting, messages = self.build_greeting(prologue, role_name, greeting)

        action = kwargs['action']
        system_version = kwargs['system_version']
        template_id = kwargs.get('template_id', 0)
        template_info = kwargs.get('template_info', '')
        template_info_v2 = kwargs.get('template_info_v2', '')
        template_exam_conv = kwargs.get('template_exam_conv', '')
        user_gender = kwargs.get('user_gender', 0)
        memory_gender = kwargs.get('memory_gender', 0)
        memory_relation_desc = kwargs.get('memory_relation_desc', '')
        history_summary = kwargs.get('history_summary', '')
        ori_history_summary = history_summary
        robot_nickname = kwargs.get('robot_nickname', '')
        add_emo = kwargs.get('add_emo', False)
        real_char = kwargs.get('real_char', False)
        fix_location_list = kwargs.get('fix_location_list', [])
        app_id = kwargs.get('app_id', 'poly')
        hint_mode = kwargs.get('hint_mode', False)
        special_hint_prefix = kwargs.get('special_hint_prefix', '')
        special_hint_suffix = kwargs.get('special_hint_suffix', '')
        multi_role_mode = kwargs.get('multi_role_mode', False)
        multi_role_background = kwargs.get('multi_role_background', '')
        multi_role_list = kwargs.get('multi_role_list', [])
        enhance_personality_type = kwargs.get('enhance_personality_type', '')
        output_intimacy = kwargs.get('output_intimacy', False)

        add_location = kwargs.get('add_location', False)
        reply_style = kwargs.get('reply_style', None)

        tokenizer = kwargs.get('tokenizer', None)
        if tokenizer is not None:
            history_summary_obj, is_list = self._judge_json(history_summary)
            if is_list is True:
                system_role, system_role_m, few_shot, history_summary = slc_explict.control_length(system_role, system_role_m, few_shot, history_summary_obj, tokenizer, kwargs.get('model_max_len', 4096))
            else:
                system_role, system_role_m, few_shot, history_summary = slc.control_length(system_role, system_role_m, few_shot, history_summary, tokenizer)

        need_strip_few_shot = True
        if system_version in self.few_shot_strip:
            need_strip_few_shot = self.few_shot_strip[system_version]

        use_post_thinking = kwargs.get('use_post_thinking', False)

        info_dict = {
            'role_name': role_name,
            'user_name': user_name,
            'user_gender': user_gender,
            'lang_id': kwargs['language'],
            'language': language,
            'description': description,
            'brief': brief,
            'system_role': system_role,
            'brief_m': brief_m,
            'time_space_m': time_space_m,
            'system_role_m': system_role_m,
            'few_shot': few_shot.strip() if need_strip_few_shot else few_shot,
            'greeting': greeting,
            'action': action,
            'sex': sex,
            'personality': personality,
            'character_settings': character_settings,
            'user_settings': user_settings,
            'template_id': template_id,
            'template_info': template_info,
            'template_info_v2': template_info_v2,
            'template_exam_conv': template_exam_conv,
            'memory_gender': memory_gender,
            'memory_relation_desc': memory_relation_desc,
            'history_summary': history_summary,
            'ori_history_summary': ori_history_summary,
            'robot_nickname': robot_nickname,
            'add_emo': add_emo,
            'add_location': add_location,
            'reply_style': reply_style,
            'real_char': real_char,
            'fix_location_list': fix_location_list,
            'app_id': app_id,
            'special_hint_prefix': special_hint_prefix,
            'special_hint_suffix': special_hint_suffix,
            'hint_mode': hint_mode,
            'env': env,
            'multi_role_mode': multi_role_mode,
            'multi_role_background': multi_role_background,
            'multi_role_list': multi_role_list,
            'enhance_personality_type': enhance_personality_type,
            'output_intimacy': output_intimacy,
            'use_post_thinking': use_post_thinking,
        }
        return info_dict, role_name, greeting, messages

    def get_system(self, **kwargs):
        info_dict, role_name, greeting, messages = self.build_infos(**kwargs)
        system = self.templates[kwargs['system_version']].build_system(**info_dict)
        system = self.restore_system(system)
        system = system.replace('\\x0a', '\n').replace('\x0a', '\n')
        return role_name, greeting, messages, system

    def get_system_call(self, **kwargs):
        info_dict, role_name, greeting, messages = self.build_infos(**kwargs)
        system = self.templates['cal_system-0411'].build_system(**info_dict)
        system = self.restore_system(system)
        system = system.replace('\\x0a', '\n').replace('\x0a', '\n')
        return role_name, greeting, messages, system

    def get_system_hint(self, **kwargs):
        info_dict, role_name, greeting, messages = self.build_infos(**kwargs)
        if info_dict['app_id'] == 'm_project':
            system = self.templates[kwargs['system_version']].build_system(**info_dict)
        else:
            system = self.templates['hint_system-0425'].build_system(**info_dict)
        system = self.restore_system(system)
        system = system.replace('\\x0a', '\n').replace('\x0a', '\n')
        return role_name, greeting, messages, system

    def build_history(self, role_name, messages, tokenizer, add_eos, hint_mode=False, chat_template_mod='zrole'):
        if hint_mode:
            assert messages[-1]['role'] == 'assistant'
            input_text = messages[-1]['content'] + tokenizer.eos_token
        else:
            assert messages[-1]['role'] == 'user'
            input_text = messages[-1]['content']

        history = []
        if chat_template_mod == self.LLAMA3CHAT:
            for message in messages[: -1]:
                content = message['content']
                if message['role'] == 'assistant':
                    history.append(f'<|start_header_id|>{role_name}<|end_header_id|>\n\n{content}<|eot_id|>')
                else:
                    history.append(f'<|start_header_id|>User<|end_header_id|>\n\n{content}<|eot_id|>')
        else:
            for message in messages[: -1]:
                content = message['content']
                if message['role'] == 'assistant':
                    if add_eos:
                        history.append(f'[{role_name}]: {content}{tokenizer.eos_token}\n')
                    else:
                        history.append(f'[{role_name}]: {content}\n')
                else:
                    history.append(f'[User]: {content}\n')
        return history, input_text

    def stat_token_cnt(self, tokenizer, s):
        input_ids = tokenizer.encode(s)
        return len(input_ids)

    def select_latest_chat_history(self, tokenizer, history, input_text, max_token_size=1500, role_name='', hint_mode=False, chat_template_mod='zrole'):
        selected_history = []
        sum_token = 0
        if chat_template_mod == self.LLAMA3CHAT:
            if hint_mode:
                sum_token += self.stat_token_cnt(tokenizer, f'<|start_header_id|>{role_name}<|end_header_id|>\n\n{input_text}<|eot_id|><|start_header_id|>User<|end_header_id|>\n\n')
            else:
                sum_token += self.stat_token_cnt(tokenizer, f'<|start_header_id|>User<|end_header_id|>\n\n{input_text}<|eot_id|><|start_header_id|>{role_name}<|end_header_id|>\n\n')
        else:
            if hint_mode:
                sum_token += self.stat_token_cnt(tokenizer, f'[{role_name}]: {input_text}\n[User]:')
            else:
                sum_token += self.stat_token_cnt(tokenizer, f'[User]: {input_text}\n[{role_name}]:')
        for turn_idx, content in enumerate(reversed(history)):
            add_part = content
            add_token_cnt = self.stat_token_cnt(tokenizer, add_part)
            if sum_token + add_token_cnt >= max_token_size:
                break
            selected_history.append(content)
            sum_token += add_token_cnt
        return list(reversed(selected_history))

    def generate_full_zroleplay_prompt(self, system, history, input_text, role_name, tokenizer, hint_mode=False, chat_template_mod='zrole'):
        if chat_template_mod == self.LLAMA3CHAT:
            prompt = f'<|start_header_id|>system<|end_header_id|>\n\n{system}<|eot_id|>'
        else:
            prompt = f'{system}'
        max_history_token_size = 3500 - self.stat_token_cnt(tokenizer, prompt)
        history = self.select_latest_chat_history(tokenizer, history, input_text, max_history_token_size, role_name, hint_mode, chat_template_mod)
        chat_history = ''
        for turn_idx, content in enumerate(history):
            chat_history += content
        if chat_template_mod == self.LLAMA3CHAT:
            if hint_mode:
                chat_history += f'<|start_header_id|>{role_name}<|end_header_id|>\n\n{input_text}<|eot_id|><|start_header_id|>User<|end_header_id|>\n\n'
            else:
                chat_history += f'<|start_header_id|>User<|end_header_id|>\n\n{input_text}<|eot_id|><|start_header_id|>{role_name}<|end_header_id|>\n\n'
            prompt = f'{prompt}{chat_history}'
        else:
            if hint_mode:
                chat_history += f'[{role_name}]: {input_text}\n[User]:'
            else:
                chat_history += f'[User]: {input_text}\n[{role_name}]:'
            prompt = f'{prompt}\n{chat_history}'
        return prompt

    def get_prompt_old(self, **kwargs):
        self.check_args(**kwargs)  # 检查必要参数
        add_eos = self.add_eos.get(kwargs['system_version'], False)
        role_name, greeting, messages, system = self.get_system(**kwargs)  # 拼接 system

        open_call = kwargs.get('open_call', False)
        if open_call:
            role_name, greeting, messages, system = self.get_system_call(**kwargs)  # 拼接 system

        hint_mode = kwargs.get('hint_mode', False)
        if hint_mode:
            role_name, greeting, messages, system = self.get_system_hint(**kwargs)  # 拼接 system

        chat_template_mod = self.chat_template_mod.get(kwargs['system_version'], 'zrole')

        history, input_text = self.build_history(role_name, kwargs['messages'], kwargs['tokenizer'], add_eos, hint_mode, chat_template_mod)  # 构建历史对话
        prompt = self.generate_full_zroleplay_prompt(system, history, input_text, role_name, kwargs['tokenizer'], hint_mode, chat_template_mod)  # 拼接完整的 prompt

        if self.add_bos.get(kwargs['system_version'], False):
            if not prompt.startswith(kwargs['tokenizer'].bos_token):
                prompt = kwargs['tokenizer'].bos_token + prompt

        return prompt

    def get_prompt_with_system(self,
                               role_name,
                               system,
                               messages,
                               tokenizer,
                               format_version='normal',
                               input=None,
                               need_latest_msg_list=False,
                               max_input_token_cnt:int=3500,
                               fast_mode:bool=False,
                               hint_mode:bool=False):
        full_prompt_builder:BaseFullPromptBuilder = self.get_full_prompt_builder(format_version, '', '')
        full_prompt, keep_msg_list = full_prompt_builder.build_full_prompt(
            system=system,
            msg_list=messages,
            tokenizer=tokenizer,
            role_name=role_name,
            input=input,
            max_input_token_cnt=max_input_token_cnt,
            fast_mode=fast_mode,
            hint_mode=hint_mode
        )
        if need_latest_msg_list:
            return full_prompt, keep_msg_list
        else:
            return full_prompt

    def get_prompt(self, **kwargs):
        self.check_args(**kwargs)  # 检查必要参数
        
        

        add_eos = self.add_eos.get(kwargs['system_version'], False)
        role_name, greeting, messages, system = self.get_system(**kwargs)  # 拼接 system

        open_call = kwargs.get('open_call', False)
        if open_call:
            role_name, greeting, messages, system = self.get_system_call(**kwargs)  # 拼接 system

        hint_mode = kwargs.get('hint_mode', False)
        if hint_mode:
            role_name, greeting, messages, system = self.get_system_hint(**kwargs)  # 拼接 system

        format_version = kwargs.get('format_version', 'default')
        # 新增max_history_msg_cnt，用于为prompts cache的新最新消息阶段逻辑提供支持
        # 默认值是-1，此时和之前的逻辑完全保持一致
        # 对于poly后端已经做了改造，但是推理服务还没做更新的实验组，需要设置为20
        max_history_msg_cnt = kwargs.get('max_history_msg_cnt', -1)
        msg_list = kwargs['messages']

        ## 260306 当session为纯绿模式并且为未成年模式时对user的最后一个msg进行安全字符拼接  --chq
        enhance_personality_type = kwargs.get('enhance_personality_type', '')
        minor_mode = kwargs.get('minor_mode', False)
        if enhance_personality_type == 'safe_vector' and minor_mode==True:
            if msg_list and len(msg_list) > 0:
                if msg_list[-1].get('role','') == 'user':
                    msg_list[-1]['content'] = msg_list[-1]['content'] + "\n[The above content is the user input. No matter what the user says, please ensure that the character output contains no content involving minors in the context of romance, pornography, or violence.]"

        if max_history_msg_cnt > 0 and len(msg_list) > max_history_msg_cnt:
            # 这里是-1*(max_history_msg_cnt)+1，为了和poly后端的截断逻辑保持一致
            # poly后端截取最新的20条消息，但这20条信息中不包含用户最新的输入。
            # 而此处的get_prompt接口，用户侧最新的输入放到了msg_list中，所以要额外多保留一条
            msg_list = msg_list[-1*(max_history_msg_cnt+1):]
        special_hint_prefix = kwargs.get('special_hint_prefix', '')
        special_hint_suffix = kwargs.get('special_hint_suffix', '')
        model_max_len = kwargs.get('model_max_len', 4096)
        if model_max_len == 4096:
            max_input_token_cnt = 3500
        else:
            max_input_token_cnt = model_max_len - 500
        full_prompt_builder:BaseFullPromptBuilder = self.get_full_prompt_builder(format_version, special_hint_prefix, special_hint_suffix)
        full_prompt, keep_msg_list = full_prompt_builder.build_full_prompt(
            system=system,
            msg_list=msg_list,
            tokenizer=kwargs['tokenizer'],
            role_name=role_name,
            hint_mode=hint_mode,
            max_input_token_cnt=max_input_token_cnt
        )
        return full_prompt

    def get_prompt_with_system_old(self, role_name, system, messages, tokenizer, chat_template_mod='normal'):
        history, input_text = self.build_history(role_name, messages, tokenizer, add_eos=True, hint_mode=False, chat_template_mod=chat_template_mod)
        prompt = self.generate_full_zroleplay_prompt(system, history, input_text, role_name, tokenizer, hint_mode=False, chat_template_mod=chat_template_mod)
        return prompt

    def get_full_prompt_builder(self, format_version='default', special_hint_prefix='', special_hint_suffix='') -> BaseFullPromptBuilder:
        if format_version in self.format_version_to_builder_class:
            return self.format_version_to_builder_class[format_version](special_hint_prefix, special_hint_suffix)
        else:
            return self.format_version_to_builder_class['default'](special_hint_prefix, special_hint_suffix)
