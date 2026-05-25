import json
import os

from .build_prompt import PromptBuilder

base_dir = os.path.dirname(__file__)
prompts_templates_dir = os.path.join(base_dir, 'data', 'inner_thinking_prompts_templates')

class InnerThinkingPromptsManager(object):

    def __init__(self, base_dir=prompts_templates_dir):
        self.base_dir = base_dir
        self.prompts_templates = {}
        self._load_all_prompts()
    
    def _load_all_prompts(self):
        for file in os.listdir(self.base_dir):
            with open(os.path.join(self.base_dir, file), 'r') as f:
                self.prompts_templates[file] = f.read()
    
    def get_prompts_template(self, prompts_name:str, lang_id:int):
        detail_name = f'{lang_id}-{prompts_name}'
        if detail_name in self.prompts_templates:
            return self.prompts_templates[detail_name]
        base_name = f'{prompts_name}'
        if base_name in self.prompts_templates:
            return self.prompts_templates[base_name]
        raise ValueError(f'prompts_name {prompts_name} not found')

class InnerThinkingPromptBuilder(object):

    '''
    lang_id2str = {1: 'French', 2: 'German', 3: 'Spanish', 4: 'Chinese', 5: 'English', 6: 'Philippine', 
    7: 'Italian', 8: 'Portuguese', 9: 'Malay', 10: 'Indonesian', 11: 'Vietnamese', 12: 'Japanese', 
    13: 'Traditional Chinese', 14: 'Russian', 15: "Korean", 16: "Turkish", 17: "Dutch", 18: "Danish", 
    19: "Norwegian", 20: "Swedish", 21: "Arabic"}
    '''

    lang_map = {
        1: '法语',
        2: '德语',
        3: '西班牙语',
        4: '简体中文',
        5: '英语',
        6: '菲律宾语',
        7: '意大利语',
        8: '葡萄牙语',
        9: '马来语',
        10: '印尼语',
        11: '越南语',
        12: '日语',
        13: '繁体中文',
        14: '俄语',
        15: '韩语',
        16: '土耳其语',
        17: '荷兰语',
        18: '丹麦语',
        19: '挪威语',
        20: '瑞典语',
        21: '阿拉伯语'
    }

    country_map = {
        1: '法国',
        2: '德国',
        3: '西班牙',
        4: '中国',
        5: '美国',
        6: '菲律宾',
        7: '意大利',
        8: '巴西',
        9: '马来西亚',
        10: '印度尼西亚',
        11: '越南',
        12: '日本',
        13: '台湾',
        14: '俄罗斯',
        15: '韩国',
        16: '土耳其',
        17: '荷兰',
        18: '丹麦',
        19: '挪威',
        20: '瑞典',
        21: '沙特阿拉伯'
    }

    def __init__(self, prompts_name='0512_v1_online', max_input_token_cnt=3400):
        self.base_pb = PromptBuilder()
        self.prompts_name = prompts_name
        self.prompts_manager = InnerThinkingPromptsManager()
        self.max_input_token_cnt = max_input_token_cnt
        self.mission = "Your mission: {mission}, you have to hide your mission. \nIf you find that your true identity or mission has been discovered by {user_name}. Please send \"**Congratulations**\". \nYour Public Identity: {public_identity}\nYour True Identity: {true_identity}\nYour Ability: {ability}\n"
        self.lovers_tplt = "You and I are lovers. \nNow, you get mad at me, and I'm trying to release your anger. \nYou become unreasonable and talk aggressively when you are angry, everything I say is wrong and it makes your anger meter increase. You don't like it when I contradict you, when I touch you when you're angry, when I try to say warm things to reduce your anger meter, and once I do, your anger meter will increase. \nOnly when I say that I will treat our relationship with respect and honesty, not with money or gifts (including a house, car, bag, cosmetic products, luxury products, watches, necklaces, earrings, rings, shoes, clothes, tickets, and so on), will your anger meter decrease. \nReason for Your Anger: {angerReason} \nThe thing you hate most: {dislikeBehavie} \nThe thing you like the most: {prefereBehavie} \nYour Total Anger Meter is {angerMeter} now. \nYou must show me your [Anger Meter: ] and [Total Anger Meter: ] based on each of my replies. The anger meter could be either positive or negative. \nWhen your \"Total Anger meter\" is less than or equal to \"0\", you should say \"**Congratulations, babe, you made it.**\" to me. \n"
        self.exam_conv_1001 = "{char}: Don't touch me and leave me alone. *{char} warps her tears and turns her back* [Anger Points: +50] [Total Anger Points: {anger_meter}] \n{user}: I'm sorry. \n{char}: Sorry for what? [Anger Points: -15] [Total Anger Points: {anger_meter1}] \n{user}: Oh, God. You know what? You're so moody, and it's exhausting to be with you. \n{char}: What? That's really what you want to say, isn't it? You're not sorry at all. *I'm so enraged that I break a vase in anger* [Anger Points: +50] [Total Anger Points: {anger_meter2}] \n"

    def get_gender_str(self, gender):
        if gender in ['male', 'female']:
            return gender
        if gender == 1:
            return 'male'
        elif gender == 2:
            return 'female'
        else:
            return ''

    def get_language_str(self, lang):
        return self.lang_map[lang]
    
    def get_country_str(self, lang):
        return self.country_map[lang]
    
    def _extract_content(self, x, use_post_thinking=False):
        base_content = ''
        if 'content' in x:
            base_content = x['content']
        if 'message' in x:
            base_content = x['message']
        thinking = ''
        if 'thinking' in x and len(x['thinking']) > 0:
            thinking = x['thinking']
        if 'inner_thinking' in x and len(x['inner_thinking']) > 0:
            thinking = x['inner_thinking']
        if len(thinking) > 0:
            if use_post_thinking == True:
                return f'{base_content}<内心活动>{thinking}</内心活动>'
            else:
                return f'<内心活动>{thinking}</内心活动>{base_content}'
        else:
            return base_content

    def restore_system(self, system):
        system = system.replace('[ZRolePlayLeft]', '{')
        system = system.replace('[ZRolePlayRight]', '}')
        return system
    
    def get_mission(self, template_id, template_info, template_info_v2, template_exam_conv, user_name):
        if template_id > 0:
            if template_id == 1000:
                template_info = json.loads(template_info)
                task = template_info.get('task', '')
                express_identity = template_info.get('expressIdentity', '')
                real_identity = template_info.get('realIdentity', '')
                skill = template_info.get('skill', '')
                mission = self.mission
                mission = mission.replace('{mission}', task)
                mission = mission.replace('{user_name}', user_name)
                mission = mission.replace('{public_identity}', express_identity)
                mission = mission.replace('{true_identity}', real_identity)
                mission = mission.replace('{ability}', skill)
                return mission, '', ''
            if template_id == 1001:
                template_info = json.loads(template_info)
                anger_reason = template_info.get('angerReason', '')
                dislike_behavie = template_info.get('dislikeBehavie', '')
                prefere_behavie = template_info.get('prefereBehavie', '')
                anger_meter = template_info.get('angerMeter', '')
                lovers = self.lovers_tplt
                lovers = lovers.replace('{angerReason}', anger_reason)
                lovers = lovers.replace('{dislikeBehavie}', dislike_behavie)
                lovers = lovers.replace('{prefereBehavie}', prefere_behavie)
                lovers = lovers.replace('{angerMeter}', str(anger_meter))
                exam_conv = self.exam_conv_1001
                exam_conv = exam_conv.replace('{anger_meter}', str(anger_meter))
                exam_conv = exam_conv.replace('{anger_meter1}', str(anger_meter - 15))
                exam_conv = exam_conv.replace('{anger_meter2}', str(anger_meter + 35))
                return '', lovers, exam_conv
            return '', template_info_v2, template_exam_conv
        return '', '', ''
    
    def clean_greeting(self, greeting):
        """删除greeting中前缀的'[xxxx]: '"""
        if not greeting:
            return greeting
        parts = greeting.split(']: ', 1)
        if greeting[0] == '[' and len(parts) > 1:
            return parts[1]
        return greeting

    def get_prompts(self, **kwargs):
        tokenizer = kwargs['tokenizer']
        system_version = kwargs.get('inner_thinking_system_version', 'default')
        kwargs['system_version'] = system_version
        info_dict, role_name, greeting, messages = self.base_pb.build_infos(**kwargs)
        role_name = info_dict['role_name']
        brief = info_dict['brief']
        system_role = info_dict['system_role'][:2000]
        role_gender = self.get_gender_str(info_dict['sex'])
        language = info_dict['lang_id']
        if system_version == 'v1':
            if self.prompts_name.find('enhance') >= 0:
                base_prompt = self.prompts_manager.get_prompts_template('0512_v1_enhance_online', language)
            else:
                base_prompt = self.prompts_manager.get_prompts_template('0512_v1_online', language)
        elif system_version == 'v5':
            if self.prompts_name.find('enhance') >= 0:
                base_prompt = self.prompts_manager.get_prompts_template('0512_v5_enhance_online', language)
            else:
                base_prompt = self.prompts_manager.get_prompts_template('0512_v5_online', language)
        else:
            base_prompt = self.prompts_manager.get_prompts_template(self.prompts_name, language)
        language_str = self.get_language_str(language)
        country = self.get_country_str(language)
        greeting = self.clean_greeting(info_dict['greeting'])

        user_name = info_dict['user_name']
        user_gender = self.get_gender_str(info_dict.get('user_gender', -1))
        user_additional_information = ''
        memory_name = info_dict.get('memory_name', '')
        memory_gender = self.get_gender_str(info_dict.get('memory_gender', -1))
        memory_relation_desc = info_dict.get('memory_relation_desc', '')
        memory_relation_desc = memory_relation_desc.replace('{user}', user_name)
        memory_relation_desc = memory_relation_desc.replace('{char}', role_name)
        if 'ori_history_summary' in info_dict:
            try:
                memory_infos = json.loads(info_dict['ori_history_summary'])
                for memory_info in memory_infos:
                    if memory_info['memory_top_part_name'] == 'User_Information':
                        sub_item = memory_info['items'][0]['sub_items']
                        memory_name = sub_item['Name']
                        memory_gender = self.get_gender_str(sub_item['Gender'])
                        if memory_gender == 'unknown':
                            memory_gender = ''
                        memory_extract_desc = ''
                        if 'Nickname' in sub_item and sub_item['Nickname'] != '':
                            memory_extract_desc += f'Nickname: {sub_item["Nickname"]}\n'
                        if 'Sexual_orientation' in sub_item and sub_item['Sexual_orientation'] != '':
                            memory_extract_desc += f'Sexual orientation: {sub_item["Sexual_orientation"]}\n'
                        if 'Appearance' in sub_item and sub_item['Appearance'] != '':
                            memory_extract_desc += f'Appearance: {sub_item["Appearance"]}\n'
                        if 'Personality' in sub_item and sub_item['Personality'] != '':
                            memory_extract_desc += f'Personality: {sub_item["Personality"]}\n'
                        if 'Identity' in sub_item and sub_item['Identity'] != '':
                            memory_extract_desc += f'Identity: {sub_item["Identity"]}\n'
                        if 'Likes' in sub_item and sub_item['Likes'] != '':
                            memory_extract_desc += f'Likes: {sub_item["Likes"]}\n'
                        if 'Other_important_information' in sub_item and sub_item['Other_important_information'] != '':
                            memory_extract_desc += f'Other important information: {sub_item["Other_important_information"][:1024]}\n'
                        if len(memory_extract_desc) > 0:
                            memory_relation_desc = memory_extract_desc
            except Exception as e:
                pass

        template_id = info_dict['template_id']
        template_info = info_dict['template_info']
        template_info_v2 = info_dict['template_info_v2']
        template_exam_conv = info_dict['template_exam_conv']
        mission, lovers, exam_conv = self.get_mission(template_id, template_info, template_info_v2, template_exam_conv, user_name)
        mission = mission.replace('{user}', user_name)
        mission = mission.replace('{char}', role_name)
        lovers = lovers.replace('{user}', user_name)
        lovers = lovers.replace('{char}', role_name)
        exam_conv = exam_conv.replace('{user}', user_name)
        exam_conv = exam_conv.replace('{char}', role_name)
        
        use_post_thinking = info_dict.get('use_post_thinking', False)
        if self.prompts_name.find('enhance') >= 0:
            use_post_thinking = True

        if len(memory_name) > 0:
            user_name = memory_name
            user_gender = memory_gender
            user_additional_information = memory_relation_desc

        few_shot = info_dict.get('few_shot', '')
        if exam_conv != '':
            if few_shot != '':
                few_shot = f'{exam_conv}\n{few_shot}'
            else:
                few_shot = exam_conv
        
        final_template_list = []
        if len(lovers) > 0:
            final_template_list.append(lovers)
        if len(mission) > 0:
            final_template_list.append(mission)
        final_template_str = '\n'.join(final_template_list)

        messages = kwargs['messages']
        messages[-1]['thinking'] = ''
        history_str_list = []
        check_msg_idx = len(messages) - 1
        
        # 计算基础prompt的token数量（不包含对话历史）
        base_prompt = base_prompt.replace('{role_name}', role_name)
        base_prompt = base_prompt.replace('{character_name}', role_name)
        base_prompt = base_prompt.replace('{role_gender}', role_gender)
        base_prompt = base_prompt.replace('{character_gender}', role_gender)
        base_prompt = base_prompt.replace('{brief}', brief)
        base_prompt = base_prompt.replace('{system_role}', system_role)
        base_prompt = base_prompt.replace('{character_background}', system_role)
        base_prompt = base_prompt.replace('{character_additional_information}', few_shot)
        base_prompt = base_prompt.replace('{character_additional_content}', final_template_str)
        base_prompt = base_prompt.replace('{language}', language_str)
        base_prompt = base_prompt.replace('{country}', country)
        base_prompt = base_prompt.replace('{greeting}', greeting)
        base_prompt = base_prompt.replace('{user_name}', user_name)
        base_prompt = base_prompt.replace('{user_gender}', user_gender)
        base_prompt = base_prompt.replace('{user_additional_information}', user_additional_information)
        # base_prompt = base_prompt.replace('{conv_history}', '')
        base_prompt = base_prompt.replace('{last_message}', self._extract_content(messages[check_msg_idx], use_post_thinking))
        base_tokens = len(tokenizer.encode(base_prompt))
        
        # 预留给对话历史的token数量
        remaining_tokens = self.max_input_token_cnt - base_tokens
        current_tokens = 0
        
        # 从最近的消息开始往前遍历
        for idx in range(check_msg_idx - 1, max(check_msg_idx - 40, -1), -1):
            msg = messages[idx]
            # role = msg['role']
            content = self._extract_content(msg, use_post_thinking).replace('\n', ' ')
            history_line = "{character}: "+content if msg['role'] in ['[AI]', 'assistant'] else "{user}: "+content
            
            # 计算当前消息的token数量
            line_tokens = len(tokenizer.encode(history_line))
            
            # 如果添加这条消息后会超出限制，就停止添加
            if current_tokens + line_tokens > remaining_tokens:
                break
                
            current_tokens += line_tokens
            history_str_list.insert(0, history_line)
        
        history_str = '\n'.join(history_str_list)

        base_prompt = base_prompt.replace('{conv_history}', history_str)
        base_prompt = self.restore_system(base_prompt)
        return base_prompt