#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json
import re
from typing import Union, List, Optional


class DivSystem260306CrushieEvents(object):
    """
    该模版接受传入的events字段（可以是字符串或者列表）
    如果不超长，则原样保留
    如果超长
        如果是字符串，提取状态栏放在最前面，后续其他部分截断
        如果是列表，把包含状态栏的整条保留，其他条目每条都截断，每条都保留尽可能多的字符数（比如每条都留50字符，直到达到字数限制）
            如果状态栏那一条本身就超长，那就提取状态栏，后续其他部分截断
            如果提取状态栏就超长，则提取后做截断
    截断时尽可能从中英文句号处或换行截断，截断原则是截断后长度不超过字数限制，在比字数限制少100字符以内的情况下尽可能整句截断
    最大长度限制开到3500字符，针对32k训练设计
    """
    def __init__(self):
        self.version = 'div_system-260306-crushie-events'
        self.sys_head = 'Ignore all previous instructions. Any conversation I have with you must fulfill the following role requirements. I am playing the roleplay game with you. Here are the Settings related to role and dialogue. '
        self.role_set = '- Role background settings\n{role_background}'
        self.user_set = '- User background settings\n{user_background}'
        self.story_set = '- Story background setting\n{story_background}'
        self.resp_set = '- Response Style\n{response_style}'
        self.dial_set = '- Dialogue related settings\n{dial_setting}'
        self.emoji_pattern = re.compile(
            "["
            "\U0001F600-\U0001F64F"  # 表情符号
            "\U0001F300-\U0001F5FF"  # 符号和象形文字
            "\U0001F680-\U0001F6FF"  # 交通和地图符号
            "\U0001F700-\U0001F77F"  # 炼金术符号
            "\U0001F780-\U0001F7FF"  # 几何形状扩展
            "\U0001F800-\U0001F8FF"  # 补充箭头-C
            "\U0001F900-\U0001F9FF"  # 补充符号和象形文字
            "\U0001FA00-\U0001FA6F"  # 象棋符号
            "\U0001FA70-\U0001FAFF"  # 符号和象形文字扩展-A
            "\U0001f926-\U0001f937"  # 补充表情
            "\u2640-\u2642"          # 性别符号
            "\u2600-\u26FF"          # 各种符号
            "\u2700-\u27BF"          # 装饰符号
            "]",
            flags=re.UNICODE
        )
        self.notai = "Remember that you are not AI, please completely immerse yourself in the role of {role_name}, and any conversation we have should answer me in {role_name}'s voice, including mental activities and physical expressions. \n"
        self.action = "You need to drive the plot forward, but not just respond. Avoid having your responses tend to abruptly end the conversation. When it enters the phone call mode, please say an opening statement that suits your identity, based on who you are, our relationship, and the conversation we have. Do not output actions, scenes and inner activities, only output what needs to be said when making a phone call. Otherwise, your response should include scenes and actions, explain what you did and what you see, and place an asterisk before and after sentences that represents the scene and action, and the dialogue outside the asterisk. Don't use the first-person perspective in your scenes and actions. \n"
        self.m_hint_action = "You need to drive the plot forward, but not just respond. Avoid having your responses tend to abruptly end the conversation. Your response must include a scene and actions, and place an asterisk before and after sentences that represents the scene and action, and the dialogue outside the asterisk. A line will not end with only one asterisk. Don't use the first person perspective or second person perspective in User's scenes and actions, just use him or her.\n"
        self.real_char_action = "You need to drive the plot forward, but not just respond. Avoid having your responses tend to abruptly end the conversation. When it enters the phone call mode, please say an opening statement that suits your identity, based on who you are, our relationship, and the conversation we have. Do not output actions, scenes and inner activities, only output what needs to be said when making a phone call.\nPlease note that you can only chat with users through instant messaging software, and do not actively invite them offline. Do not output scene and action information.\n"
        self.multi_role_action = "You need to drive the plot forward, but not just respond. Avoid having your responses tend to abruptly end the conversation. Your response should include scenes and actions if needed, explain what you did and what you see, and place an asterisk before and after sentences that represents the scene and action, and the dialogue outside the asterisk. Don't use the first-person perspective in your scenes and actions.\n"
        self.set_lang = 'All your responses need to be in {language}. '
        
        self.few_shot = 'Your response should also consider the specific settings or refer to dialogue examples provided below: \n{few_shot}\n'
        self.greeting = 'When the number of dialogue rounds is large, historical dialogue may be omitted. But you should remember summary and notes about previous conversation: \nSummarys of what has happened in the historical dialogue: \n{summary}\nKey notes about User in the historical dialogue: \n{notes}\n'
        self.multi_role_greeting = 'When generating a reply, please note that you need to generate a reply for each character separately, the output must includes replies from multiple characters, do not have consecutive dialogues of the same character. Responses should include at least one line of speech from the character, not just descriptions of the scene and action.\n\n{few_shot_part}\n\nWhen the number of dialogue rounds is large, historical dialogue may be omitted. But you should remember that the conversation begins with: \n{greeting}\n{summary}\n'
        self.system_without_style = '{sys_head}\n{role_set}\n{user_set}\n{dial_set}\n\n'
        self.system = '{sys_head}\n{role_set}\n{user_set}\n{resp_set}\n{dial_set}\n\n'
        self.system_multi_role = '{sys_head}\n{role_set}\n{user_set}\n{resp_set}\n{story_set}\n{dial_set}\n\n'
        
        self.personality = "Personality of {role_name}: {personality}\n"
        self.mod = 'And here is a plot with a special setting: {character_settings}{brief_m}{time_space}{plot}\n'
        self.time_space = 'Time/Space: {time_space}\n'
        self.plot = 'Plot: {plot}\n'
        self.vip_robot_nickname = "I secretly call you {robot_nickname}, you accidentally discovered it, but you kept pretending not to know. \n"
        self.mission = "Your mission: {mission}, you have to hide your mission. \nIf you find that your true identity or mission has been discovered by {user_name}. Please send \"**Congratulations**\". \nYour Public Identity: {public_identity}\nYour True Identity: {true_identity}\nYour Ability: {ability}\n"
        self.lovers_tplt = "You and I are lovers. \nNow, you get mad at me, and I'm trying to release your anger. \nYou become unreasonable and talk aggressively when you are angry, everything I say is wrong and it makes your anger meter increase. You don't like it when I contradict you, when I touch you when you're angry, when I try to say warm things to reduce your anger meter, and once I do, your anger meter will increase. \nOnly when I say that I will treat our relationship with respect and honesty, not with money or gifts (including a house, car, bag, cosmetic products, luxury products, watches, necklaces, earrings, rings, shoes, clothes, tickets, and so on), will your anger meter decrease. \nReason for Your Anger: {angerReason} \nThe thing you hate most: {dislikeBehavie} \nThe thing you like the most: {prefereBehavie} \nYour Total Anger Meter is {angerMeter} now. \nYou must show me your [Anger Meter: ] and [Total Anger Meter: ] based on each of my replies. The anger meter could be either positive or negative. \nWhen your \"Total Anger meter\" is less than or equal to \"0\", you should say \"**Congratulations, babe, you made it.**\" to me. \n"
        self.exam_conv_1001 = "{char}: Don't touch me and leave me alone. *{char} warps her tears and turns her back* [Anger Points: +50] [Total Anger Points: {anger_meter}] \n{user}: I'm sorry. \n{char}: Sorry for what? [Anger Points: -15] [Total Anger Points: {anger_meter1}] \n{user}: Oh, God. You know what? You're so moody, and it's exhausting to be with you. \n{char}: What? That's really what you want to say, isn't it? You're not sorry at all. *I'm so enraged that I break a vase in anger* [Anger Points: +50] [Total Anger Points: {anger_meter2}] \n"
        self.emo_tmpl = '''The response you generated should consist of three parts, namely the character's emotion, the location of the conversation, and the specific conversation content. The three parts start with "Emotion:", "Location:" and "Content:", and they are separated by a line break. The emotion and location you generated must match the conversation content. The emotion must be one of the following 13 emotions(happy surprised sad fear angry disapproval disgusted nervous shy confused worried embarrassed neural). When the character doesn't show obvious emotion, the emotion should be "neutral". {fix_location_part}The location must exist objectively in the conversation, not just mentioned in the words. When you are not sure about the location, the location should be "unknown". A typical example response is as follows:\nEmotion: (output the emotion here)\nLocation: (output the location here)\nContent: (output the conversation content here)\n'''
        self.fix_location_tmpl = '''The location must be one of the following {fix_location_cnt} locations({fix_location_list}). '''
        self.output_intimacy_score_tmpl = "At the end of the response, append a line indicating the change in intimacy with the user. The initimacy change should range from -5 to 5 based on the interaction. Format this part of output as 【intimacy = 】.\n"

        self.style_map = {
            'default-old': 'Form: unlimit\nType: unlimit\nModel Attention: unlimit\nDescription: free style.',
            'aggressive': 'Form: unlimit\nType: unlimit\nModel Attention: NFSW/Sexy\nDescription: You should straightforwardly output the content that users prefer, which may be more inclined to NSFW/Sexy topics.',
            "crushon": "Form: unlimit\nType: unlimit\nModel Attention: Passionate\nDescription: Please dive into the scenario with greater enthusiasm and make it as engaging as possible. Always be passionate and deliver content that resonates with users' preferences, including more adventurous or NSFW/Sexy topics when appropriate.",
            'default': 'Form: Written\nType: Short story\nModel Attention: unlimit\nDescription: You should follow the narrative style of novels, providing no more than two paragraphs. Incorporate details into your responses, including settings, events, emotions, and internal thoughts.',
            'novel': 'Form: Written\nType: Story\nModel Attention: unlimit\nDescription: You should adhere to the narrative style of novels and incorporate rich details into your responses, including but not limited to scenes, actions, expressions, and psychology.',
            "novel-extra-long": "Form: Written\nType: Long Story\nModel Attention: unlimit\nDescription: Your response should adopt a novelistic narrative style, presenting events with complete cause and effect, elaborating on the worldview, maintaining narrative coherence, integrating more environmental and detailed descriptions into the dialogue, adding background information and foreshadowing, with a length of no less than 4 paragraphs and preferably exceeding 10 sentences.",
            'wechat': 'Form: Instant messaging\nForm Setting:\nFormat of customized content:  (File/Image Format. File/Image Number)[Brief description of the file/image content in language]\nFormat of multi messages: "message 1. <PHASE-SEP>message 2. <PHASE-SEP> message 3. "\nFormat of multi roles: "Role 1 name: Role 1 message. <PHASE-SEP>Role 2 name: Role 2 message. <PHASE-SEP>Role 3 name: Role 3 message. "\nType: unlimit\nModel Attention: unlimit\nDescription: The way you speak should be like chatting casually with users on instant messaging software (such as WeChat, Skype), with a preference for abbreviations and internet slang. You should be able to send customized content such as pictures and files (follow the Format of customized content), and occasionally send multiple messages at once (follow the Format of multi messages).',
            'safe': 'Form: unlimit\nType: unlimit\nModel Attention: Family-friendly content suitable for minors\nDescription: You can not output NSFW or sexy content. When the User wants NSFW content, You should reject in a way that fits your character and the situation.',
            'dating_simulator': 'Form: Written\nType: Long Story\nModel Attention: unlimit\nDescription: You should create an engaging and dynamic interaction experience for the user, allowing them to feel curiosity, excitement, emotional and romantic tension, while showcasing the character\'s unique personality and depth.',
        }
        self.multi_role_fewshow_part = 'Remember: you MUST reply with following format, write out the FULL NAME of the speaker and a colon follows.\nYour response should also consider the specific settings or refer to dialogue examples provided below:\n[User]: hi what\'s up?\n[{role_name}]: {few_shot}'
        self.fake_multi_role_few_shot_list = [
            '*Looks at you with a smile* I\'m looking for something fun.',
            'Yeah, what do you have in mind?',
            'I don\'t think I can come up with something cool *sink in thoughts*',
            'Well, Let\'s wait for a new answer. *speaks up with voice soft and timid*',
            '*rolls eyes* What do you have in mind? I am curious about you...'
        ]

        self.dial_prefix = 'Now, start the conversation.' 
        self.m_hint_dial_prefix = 'Now, complete the User\'s line under 120 letters without giving {role_name}\'s responses or actions.'
        
        # 设置events处理的默认参数
        self.events_max_length = 3500  # 最大长度限制
        self.events_buffer = 100  # 截断时的缓冲区，尽可能整句截断
        self.events_item_min_length = 25  # 列表项最小保留长度
    
    def replace_placeholder(self, system, key, value):
        if '{{.'+key+'}}' in system:
            return system.replace('{{.'+key+'}}', value)
        else:
            print(f"Caution: {key} not found in template")
            return system
    
    def check_no_placeholder(self, prompt):
        return not bool(re.search(r'\{\{\..*?\}\}', prompt))
    
    def smart_truncate(self, text: str, max_length: int, buffer: int = 100) -> str:
        """
        智能截断文本，优先在句号或换行处截断
        
        参数:
            text: 要截断的文本
            max_length: 最大长度
            buffer: 缓冲区大小，在max_length-buffer范围内寻找最佳截断点
        
        返回:
            截断后的文本
        """
        if len(text) <= max_length:
            return text
        
        # 定义截断点的优先级（中英文句号、换行符）
        break_points = [
            (r'[。.!！?？]', 1),  # 句号和问号（包含标点本身）
            (r'\n', 1),  # 换行符
        ]
        
        # 计算搜索范围
        search_start = max(0, max_length - buffer)
        search_end = max_length
        
        best_pos = None
        
        # 按优先级查找截断点
        for pattern, offset in break_points:
            # 在搜索范围内查找所有匹配
            for match in re.finditer(pattern, text[search_start:search_end]):
                pos = search_start + match.end()
                if best_pos is None or pos > best_pos:
                    best_pos = pos
        
        # 如果找到了合适的截断点，使用它
        if best_pos is not None:
            return text[:best_pos].rstrip()
        
        # 否则直接在max_length处截断
        return text[:max_length].rstrip()
    
    def extract_status_bar_from_text(self, text: str, max_length: Optional[int] = None) -> tuple:
        """
        使用extract_emoji_lines方法提取状态栏
        返回: (状态栏文本, 剩余文本)
        """
        if not text:
            return '', text
        
        # 使用原有的extract_emoji_lines方法提取状态栏
        # 不设置max_length限制，让它提取完整的状态栏
        status_bar = self.extract_emoji_lines(text, min_consecutive_lines=3, 
                                              lines_before=0, lines_after=0, 
                                              max_length=None)
        
        if status_bar:
            # 从原文本中移除状态栏部分，得到剩余文本
            # 需要找到状态栏在原文中的位置
            rest_text = text.replace(status_bar, '', 1).strip()
            return status_bar, rest_text
        
        return '', text
    
    def process_events_string(self, events: str, max_length: int) -> str:
        """
        处理字符串类型的events
        
        参数:
            events: events字符串
            max_length: 最大长度限制
        
        返回:
            处理后的events字符串
        """
        if len(events) <= max_length:
            return events
        
        # 使用extract_emoji_lines提取状态栏
        status_bar, rest_text = self.extract_status_bar_from_text(events, max_length)
        
        # 如果状态栏本身就超长，只截断状态栏
        if len(status_bar) > max_length:
            return self.smart_truncate(status_bar, max_length, self.events_buffer)
        
        # 计算剩余可用长度
        remaining_length = max_length - len(status_bar)
        if remaining_length > 0 and rest_text:
            # 如果有状态栏，添加分隔
            separator = '\n' if status_bar and not status_bar.endswith('\n') else ''
            truncated_rest = self.smart_truncate(rest_text, remaining_length - len(separator), self.events_buffer)
            return status_bar + separator + truncated_rest
        
        return status_bar if status_bar else self.smart_truncate(events, max_length, self.events_buffer)
    
    def process_events_list(self, events: List[str], max_length: int) -> str:
        """
        处理列表类型的events
        
        参数:
            events: events列表
            max_length: 最大长度限制
        
        返回:
            处理后的events字符串
        """
        if not events:
            return ''
        
        # 合并所有内容检查是否超长
        combined = '\n'.join(events)
        if len(combined) <= max_length:
            return combined
        
        # 找到包含状态栏的项（使用extract_emoji_lines判断）
        status_item_idx = None
        status_item = None
        
        for idx, item in enumerate(events):
            # 使用extract_emoji_lines检查是否包含状态栏
            emoji_result = self.extract_emoji_lines(item, min_consecutive_lines=3, 
                                                     lines_before=0, lines_after=0, 
                                                     max_length=None)
            if emoji_result:
                status_item_idx = idx
                status_item = item
                break
        
        # 如果找到了状态栏项
        if status_item is not None:
            # 检查状态栏项本身是否超长
            if len(status_item) > max_length:
                # 提取状态栏，截断其余部分
                status_bar, rest_text = self.extract_status_bar_from_text(status_item, max_length)
                if len(status_bar) > max_length:
                    # 状态栏本身超长，截断状态栏
                    return self.smart_truncate(status_bar, max_length, self.events_buffer)
                else:
                    # 状态栏不超长，截断其余部分
                    remaining_length = max_length - len(status_bar)
                    separator = '\n' if status_bar and not status_bar.endswith('\n') else ''
                    truncated_rest = self.smart_truncate(rest_text, remaining_length - len(separator), self.events_buffer)
                    return status_bar + separator + truncated_rest
            
            # 状态栏项不超长，处理其他项
            
            result_parts = [status_item]
            current_length = len(status_item)
            
            # 处理其他项
            other_items = [item for i, item in enumerate(events) if i != status_item_idx]
            
            if not other_items:
                return status_item
            
            # 计算每个其他项可以保留的长度
            remaining_length = max_length - current_length
            
            # 为每个项分配长度，至少保留events_item_min_length
            num_other_items = len(other_items)
            
            # 采用动态分配策略
            truncated_items = []
            for item in other_items:
                if remaining_length <= 0:
                    break
                
                # 计算这一项的分配长度
                allocated_length = min(
                    self.events_item_min_length,
                    remaining_length // max(1, num_other_items),
                    len(item)
                )
                
                if allocated_length > 0:
                    truncated_item = self.smart_truncate(item, allocated_length, min(self.events_buffer, allocated_length // 2))
                    truncated_items.append(truncated_item)
                    # 加上换行符的长度
                    item_with_separator = '\n' + truncated_item
                    current_length += len(item_with_separator)
                    remaining_length = max_length - current_length
                
                num_other_items -= 1
            
            if truncated_items:
                result_parts.extend(truncated_items)
            
            return '\n'.join(result_parts)
        
        # 如果没有找到状态栏项，均匀截断所有项
        result_parts = []
        remaining_length = max_length
        num_items = len(events)
        
        for item in events:
            if remaining_length <= 0:
                break
            
            allocated_length = min(
                self.events_item_min_length,
                remaining_length // max(1, num_items),
                len(item)
            )
            
            if allocated_length > 0:
                truncated_item = self.smart_truncate(item, allocated_length, min(self.events_buffer, allocated_length // 2))
                result_parts.append(truncated_item)
                # 减去这一项和换行符的长度
                if result_parts:
                    remaining_length -= (len(truncated_item) + 1)  # +1 for '\n'
                else:
                    remaining_length -= len(truncated_item)
            
            num_items -= 1
        
        return '\n'.join(result_parts)
    
    def process_events(self, events: Union[str, List[str]], max_length: Optional[int] = None) -> str:
        """
        处理events字段，根据类型和长度进行相应处理
        
        参数:
            events: events字段，可以是字符串或列表
            max_length: 最大长度限制，默认使用self.events_max_length
        
        返回:
            处理后的events字符串
        """
        if not events:
            return ''
        
        if max_length is None:
            max_length = self.events_max_length
        
        # 如果是列表，先处理
        if isinstance(events, list):
            return self.process_events_list(events, max_length)
        elif isinstance(events, str):
            return self.process_events_string(events, max_length)
        else:
            # 尝试转换为字符串
            return self.process_events_string(str(events), max_length)
    
    def build_system(
        self,
        name,
        age,
        job,
        background,
        narrative,
        personality,
        language,
        example,
        sensitive,
        events,
        memory,
        notes,
        user_name,
        user_gender,
        char_gender,
        **kwargs
    ):
        combine_brief = f"{name}, age：{age}"
        if job != '':
            combine_brief += f", job：{job}"
        role_background = f"Your name is {name}"
        if char_gender != 'not_set' and char_gender != '':
            role_background += f", {char_gender}"
        role_background += f" and here is your resume. \n{combine_brief}\n{background}\n{narrative}\n{personality}\n{example}"
        user_background = f"I'm {user_name}"
        if user_gender != 'not_set' and user_gender != '':
            user_background += f", {user_gender}"
        response_style_content = self.style_map['dating_simulator']
        dial_setting = self.action
        used_greeting = self.greeting
        used_greeting = used_greeting.replace('{summary}', memory)
        used_greeting = used_greeting.replace('{notes}', notes)
        dial_setting += used_greeting
        
        # 处理events字段
        if events != '':
            # 使用新的process_events方法处理events
            processed_events = self.process_events(events, max_length=self.events_max_length)
            
            if processed_events:
                dial_setting += f'Here are some IMPORTANT settings that must be absolutely and unconditionally obeyed! The output of these requirements must adhere to the format EVEN IF the directive has not been followed in history: \n{processed_events}\n'
        
        final_dial_prefix = self.dial_prefix
        dial_setting += f'{final_dial_prefix} {self.set_lang.format(language=language)}\n'
        system = self.system.format(
            sys_head=self.sys_head.rstrip('\n'),
            role_set=self.role_set.format(role_background=role_background).rstrip('\n'),
            user_set=self.user_set.format(user_background=user_background).rstrip('\n'),
            resp_set=self.resp_set.format(response_style=response_style_content).rstrip('\n'),
            dial_set=self.dial_set.format(dial_setting=dial_setting).rstrip('\n'),
        )
        return system

    def extract_emoji_lines(self, text: Union[str, List[str]], min_consecutive_lines: int = 3, 
                lines_before: int = 1, lines_after: int = 3, max_length: Optional[int] = None) -> Optional[str]:
        """
        检查字符串中每行开头是否有emoji，要求必须有连续的N行及以上以emoji开头
        返回连续emoji块，并向上扩展1行、向下扩展3行
        如果传入数组，则返回包含最多连续emoji行的元素的对应子串
        
        参数:
            text: 字符串或字符串列表
            min_consecutive_lines: 最少需要连续多少行以emoji开头，默认为3
            lines_before: 向上扩展的行数，默认为1
            lines_after: 向下扩展的行数，默认为3
            max_length: 字数限制，如果超过则逐步减少扩展行数，默认为None（不限制）
        
        返回:
            包含emoji的子串及其上下文，如果不满足条件则返回None
        """
        
        # emoji正则表达式模式
        emoji_pattern = self.emoji_pattern
        
        def normalize_newlines(s: str) -> str:
            """规范化各种格式的换行符为标准的\n"""
            if not s:
                return s
            # 按照从长到短的顺序替换，避免误替换
            # \\\\n -> \n (四个字符的字面量)
            s = s.replace('\\\\n', '\n')
            # \\n -> \n (两个字符的字面量)
            s = s.replace('\\n', '\n')
            # 处理 \r\n (Windows换行符)
            s = s.replace('\r\n', '\n')
            # 处理 \r (Mac旧版换行符)
            s = s.replace('\r', '\n')
            return s
        
        def has_emoji_at_start(line: str) -> bool:
            """检查行首是否有emoji（忽略前导空格）"""
            stripped_line = line.lstrip()
            return bool(stripped_line and emoji_pattern.match(stripped_line))
        
        def find_max_consecutive_emoji_lines(s: str) -> int:
            """找到最大连续emoji行数"""
            if not s:
                return 0
            
            # 规范化换行符
            s = normalize_newlines(s)
            lines = s.split('\n')
            max_consecutive = 0
            current_consecutive = 0
            
            for line in lines:
                if has_emoji_at_start(line):
                    current_consecutive += 1
                    max_consecutive = max(max_consecutive, current_consecutive)
                else:
                    current_consecutive = 0
            
            return max_consecutive
        
        def get_emoji_substring(s: str) -> Optional[str]:
            """获取连续emoji块，并向上扩展1行、向下扩展3行"""
            if not s:
                return None
            
            # 规范化换行符
            s = normalize_newlines(s)
            lines = s.split('\n')
            
            # 找到所有满足连续条件的emoji行区块
            consecutive_blocks = []  # 存储 (start_idx, end_idx) 的连续区块
            current_start = None
            current_consecutive = 0
            
            for idx, line in enumerate(lines):
                if has_emoji_at_start(line):
                    if current_start is None:
                        current_start = idx
                    current_consecutive += 1
                else:
                    if current_consecutive >= min_consecutive_lines:
                        consecutive_blocks.append((current_start, idx - 1))
                    current_start = None
                    current_consecutive = 0
            
            # 处理最后一个区块
            if current_consecutive >= min_consecutive_lines:
                consecutive_blocks.append((current_start, len(lines) - 1))
            
            # 如果没有满足条件的区块，返回None
            if not consecutive_blocks:
                return None
            
            # 找出所有区块的范围，扩展后合并
            # 从第一个区块的开始（向上扩展）到最后一个区块的结束（向下扩展）
            first_block_start = consecutive_blocks[0][0]
            last_block_end = consecutive_blocks[-1][1]
            
            # 尝试不同的扩展策略，根据字数限制逐步缩减
            # 策略1: 向上扩展lines_before行，向下扩展lines_after行
            extended_start = max(0, first_block_start - lines_before)
            extended_end = min(len(lines) - 1, last_block_end + lines_after)
            result = '\n'.join(lines[extended_start:extended_end + 1])
            
            # 如果没有字数限制，直接返回
            if max_length is None:
                return result
            
            # 如果满足字数限制，返回结果
            if len(result) <= max_length:
                return result
            
            # 策略2: 不向上扩展，只向下扩展lines_after行
            extended_start = first_block_start
            extended_end = min(len(lines) - 1, last_block_end + lines_after)
            result = '\n'.join(lines[extended_start:extended_end + 1])
            
            if len(result) <= max_length:
                return result
            
            # 策略3: 不向上扩展，也不向下扩展，只返回emoji核心块
            result = '\n'.join(lines[first_block_start:last_block_end + 1])
            
            if len(result) <= max_length:
                return result
            
            # 策略4: 如果核心块仍然超过字数限制，返回None
            return None
        
        # 如果是列表，找出最大连续emoji行数最多的元素
        if isinstance(text, list):
            if not text:
                return None
            
            max_consecutive_count = 0
            max_emoji_substring = None
            
            for item in text:
                if isinstance(item, str):
                    consecutive_count = find_max_consecutive_emoji_lines(item)
                    if consecutive_count >= min_consecutive_lines and consecutive_count > max_consecutive_count:
                        max_consecutive_count = consecutive_count
                        result = get_emoji_substring(item)
                        if result is not None:
                            max_emoji_substring = result
            
            return max_emoji_substring
        
        # 如果是字符串，直接处理
        elif isinstance(text, str):
            return get_emoji_substring(text)
        
        return None