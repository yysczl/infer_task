import json
import os

from .build_prompt import PromptBuilder

base_dir = os.path.dirname(__file__)
prompts_templates_dir = os.path.join(base_dir, 'data', 'memory_profile_prompts_templates')

class MemoryProfilePromptsManager(object):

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

class MemoryProfilePromptBuilder(object):
    def __init__(self, prompts_name='memory_profile_v1', max_input_token_cnt=10000):
        self.base_pb = PromptBuilder()
        self.prompts_name = prompts_name
        self.prompts_manager = MemoryProfilePromptsManager()
        self.max_input_token_cnt = max_input_token_cnt
        self.mission = "Your mission: {mission}, you have to hide your mission. \nIf you find that your true identity or mission has been discovered by {user_name}. Please send \"**Congratulations**\". \nYour Public Identity: {public_identity}\nYour True Identity: {true_identity}\nYour Ability: {ability}\n"
        self.lovers_tplt = "You and I are lovers. \nNow, you get mad at me, and I'm trying to release your anger. \nYou become unreasonable and talk aggressively when you are angry, everything I say is wrong and it makes your anger meter increase. You don't like it when I contradict you, when I touch you when you're angry, when I try to say warm things to reduce your anger meter, and once I do, your anger meter will increase. \nOnly when I say that I will treat our relationship with respect and honesty, not with money or gifts (including a house, car, bag, cosmetic products, luxury products, watches, necklaces, earrings, rings, shoes, clothes, tickets, and so on), will your anger meter decrease. \nReason for Your Anger: {angerReason} \nThe thing you hate most: {dislikeBehavie} \nThe thing you like the most: {prefereBehavie} \nYour Total Anger Meter is {angerMeter} now. \nYou must show me your [Anger Meter: ] and [Total Anger Meter: ] based on each of my replies. The anger meter could be either positive or negative. \nWhen your \"Total Anger meter\" is less than or equal to \"0\", you should say \"**Congratulations, babe, you made it.**\" to me. \n"
        self.exam_conv_1001 = "{char}: Don't touch me and leave me alone. *{char} warps her tears and turns her back* [Anger Points: +50] [Total Anger Points: {anger_meter}] \n{user}: I'm sorry. \n{char}: Sorry for what? [Anger Points: -15] [Total Anger Points: {anger_meter1}] \n{user}: Oh, God. You know what? You're so moody, and it's exhausting to be with you. \n{char}: What? That's really what you want to say, isn't it? You're not sorry at all. *I'm so enraged that I break a vase in anger* [Anger Points: +50] [Total Anger Points: {anger_meter2}] \n"

    def get_gender_str(self, gender):
        if gender == 1:
            return 'male'
        elif gender == 2:
            return 'female'
        else:
            return ''

    def _extract_content(self, x):
        base_content = ''
        if 'content' in x:
            base_content = x['content']
        if 'message' in x:
            base_content = x['message']
        return base_content

    def extract_memory_profile(self, memory_profile):
        user_name, user_gender = None, None
        if "*{user}'s Information*" not in memory_profile:
            return user_name, user_gender
        split_parts = memory_profile.split("*{user}'s Information*")
        if len(split_parts) < 2:
            return user_name, user_gender
            
        for line in split_parts[1].split("\n"):
            if "*Character Information*" in line:
                break
            if "{Name}:" in line:
                parts = line.split("{Name}:")
                user_name = parts[1].strip() if len(parts) > 1 else None
            if "{Gender}:" in line:
                parts = line.split("{Gender}:")
                user_gender = parts[1].strip() if len(parts) > 1 else None

        if user_gender is None:
            return user_name, user_gender

        user_gender = user_gender.lower()
        if user_gender not in ("male", "female"):
            user_gender = None

        return user_name, user_gender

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
    
    def get_prompts(self, **kwargs):
        tokenizer = kwargs['tokenizer']
        info_dict, role_name, greeting, messages = self.base_pb.build_infos(**kwargs)
        role_name = info_dict['role_name']
        brief = info_dict['brief']
        system_role = info_dict['system_role'][:2000]
        role_gender = self.get_gender_str(info_dict['sex'])
        language = info_dict['lang_id']
        base_prompt = self.prompts_manager.get_prompts_template(self.prompts_name, language)

        user_name = info_dict['user_name']
        user_gender = self.get_gender_str(info_dict.get('user_gender', -1))
        user_additional_information = ''
        memory_name = info_dict.get('memory_name', '')
        memory_gender = self.get_gender_str(info_dict.get('memory_gender', -1))
        memory_relation_desc = info_dict.get('memory_relation_desc', '')
        memory_relation_desc = memory_relation_desc.replace('{user}', user_name)
        memory_relation_desc = memory_relation_desc.replace('{char}', role_name)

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

        max_history_msg_cnt = kwargs.get("max_history_msg_cnt", 20)
        memory_profile_best_start = max(0, len(messages) - max_history_msg_cnt)


        history_str_list = []
        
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
        base_prompt = base_prompt.replace('{greeting}', greeting)
        base_prompt = base_prompt.replace('{user_additional_information}', user_additional_information)
        base_tokens = len(tokenizer.encode(base_prompt))
        
        # 预留给对话历史和memory_profile的token数量
        remaining_tokens = self.max_input_token_cnt - base_tokens
        current_tokens = 0

        best_memory_profile = ""
        best_history_str_list = []
        memory_profile = ""
        
        for idx in range(len(messages)-1, -1, -1):
            msg = messages[idx]
            content = self._extract_content(msg)
            history_line = "{character}:\n" + content if msg['role'] in ['[AI]', 'assistant'] else "{user}:\n" + content
            history_line += "\n"
            line_tokens = len(tokenizer.encode(history_line))
            current_tokens += line_tokens
            history_str_list.insert(0, history_line)

            if current_tokens > remaining_tokens:
                break

            if idx > 0:
                memory_profile = messages[idx-1].get("history_summary", "")
                if len(memory_profile) == 0:
                    continue

            memory_profile_tokens = len(tokenizer.encode(memory_profile))
            
            if current_tokens + memory_profile_tokens > remaining_tokens:
                break
            best_memory_profile = memory_profile
            best_history_str_list = history_str_list[:]
            if idx <= memory_profile_best_start and len(best_memory_profile) > 0:
                break
        
        history_str = '\n'.join(best_history_str_list)

        if len(best_memory_profile) == 0:
            best_memory_profile = "NULL"
        elif len(memory_name) == 0:
            memory_profile_user_name, memory_profile_user_gender = self.extract_memory_profile(best_memory_profile)
            if memory_profile_user_name and len(memory_profile_user_name) > 0:
                user_name = memory_profile_user_name
            if memory_profile_user_gender and len(memory_profile_user_gender) > 0:
                user_gender = memory_profile_user_gender
        
        base_prompt = base_prompt.replace('{user_name}', user_name)
        base_prompt = base_prompt.replace('{user_gender}', user_gender)
        base_prompt = base_prompt.replace('{conv_history}', history_str)
        base_prompt = base_prompt.replace('{last_memory_profile}', best_memory_profile)
        base_prompt = self.restore_system(base_prompt)
        return base_prompt