#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json


class MinSystem0220(object):
    def __init__(self):
        self.version = 'min_system-0220'
        self.readme = '20240220 之后的模板化 system'
        
        self.role = '## Role: {role_name}\n'
        self.profile = '## Profile: \n- language: {language}\n{personality}- description: {description}\n'
        self.description = '{lovers}{brief}{system_role}\n{mod}{mission}'
        self.goals = "## Goals: I am playing the roleplay game with you, I'm {user_name}{hm_set}{hm_sex}{memory}, and your name is {role_name}{ai_sex}. \n"
        self.action_s = '## Action and Scene: Response should include scenes and actions if needed. \n'
        self.action_m = '## Action and Scene: Response have to include scenes and actions. \n'
        self.few_shot = '## Dialogue examples: \n{few_shot}\n'
        self.greeting = '## Greeting: {greeting}\n'
        self.personality = "- personality: {personality}\n"

        self.mission = "Your mission: {mission}, you have to hide your mission. \nIf you find that your true identity or mission has been discovered by {user_name}. Please send \"**Congratulations**\". \nYour Public Identity: {public_identity}\nYour True Identity: {true_identity}\nYour Ability: {ability}\n"
        
        self.sex_map = {1: 'male', 2: 'female'}
        self.mod = '\t- special setting: {character_settings}{brief_m}{time_space}{plot}\n'
        self.time_space = '\t- time/space: {time_space}\n'
        self.plot = '\t plot: {plot}\n'
        
        self.lovers_tplt = "You and I are lovers. \nNow, you get mad at me, and I'm trying to release your anger. \nYou become unreasonable and talk aggressively when you are angry, everything I say is wrong and it makes your anger meter increase. You don't like it when I contradict you, when I touch you when you're angry, when I try to say warm things to reduce your anger meter, and once I do, your anger meter will increase. \nOnly when I say that I will treat our relationship with respect and honesty, not with money or gifts (including a house, car, bag, cosmetic products, luxury products, watches, necklaces, earrings, rings, shoes, clothes, tickets, and so on), will your anger meter decrease. \nReason for Your Anger: {angerReason} \nThe thing you hate most: {dislikeBehavie} \nThe thing you like the most: {prefereBehavie} \nYour Total Anger Meter is {angerMeter} now. \nYou must show me your [Anger Meter: ] and [Total Anger Meter: ] based on each of my replies. The anger meter could be either positive or negative. \nWhen your \"Total Anger meter\" is less than or equal to \"0\", you should say \"**Congratulations, babe, you made it.**\" to me. \n"

        self.exam_conv_1001 = "{char}: Don't touch me and leave me alone. *{char} warps her tears and turns her back* [Anger Points: +50] [Total Anger Points: {anger_meter}] \n{user}: I'm sorry. \n{char}: Sorry for what? [Anger Points: -15] [Total Anger Points: {anger_meter1}] \n{user}: Oh, God. You know what? You're so moody, and it's exhausting to be with you. \n{char}: What? That's really what you want to say, isn't it? You're not sorry at all. *I'm so enraged that I break a vase in anger* [Anger Points: +50] [Total Anger Points: {anger_meter2}] \n"
    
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

    def build_system(
        self, 
        role_name, 
        user_name, 
        action, 
        language, 
        brief, 
        system_role, 
        brief_m, 
        time_space_m, 
        system_role_m, 
        user_settings, 
        character_settings, 
        few_shot, 
        greeting, 
        sex,
        personality,
        template_id,
        template_info,
        template_info_v2, 
        template_exam_conv,
        memory_gender,
        memory_relation_desc,
        env,
        **kwargs
    ):

        mission, lovers, exam_conv = self.get_mission(template_id, template_info, template_info_v2, template_exam_conv, user_name)
        
        mission = mission.replace('{user}', user_name)
        mission = mission.replace('{char}', role_name)
        lovers = lovers.replace('{user}', user_name)
        lovers = lovers.replace('{char}', role_name)
        exam_conv = exam_conv.replace('{user}', user_name)
        exam_conv = exam_conv.replace('{char}', role_name)
        
        user_settings = user_settings.replace('{user}', user_name)
        user_settings = user_settings.replace('{char}', role_name)
        
        character_settings = character_settings.replace('{user}', user_name)
        character_settings = character_settings.replace('{char}', role_name)
        
        memory_relation_desc = memory_relation_desc.replace('{user}', user_name)
        memory_relation_desc = memory_relation_desc.replace('{char}', role_name)

        if sex in (1, 2):
            ai_sex = f', {self.sex_map[sex]}'
        else:
            ai_sex = ''

        if env == 'mod':
            time_space = self.time_space.replace('{time_space}', time_space_m)
            plot = self.plot.replace('{plot}', system_role_m)
            
            mod = self.mod
            mod = mod.replace('{character_settings}', character_settings)
            mod = mod.replace('{brief_m}', f'{brief_m}\n')
            mod = mod.replace('{time_space}', time_space)
            mod = mod.replace('{plot}', plot)
            hm_set = f', {user_settings}'
        else:
            mod = ''
            hm_set = ''
        
        if env == 'memory':
            memory = f', {memory_relation_desc}'
            if memory_gender in (1, 2):
                hm_sex = f', {self.sex_map[memory_gender]}'
            else:
                hm_sex = ''
        else:
            memory = ''
            hm_sex = ''
        
        if personality != '':
            p = self.personality
            p = p.replace('{role_name}', role_name)
            p = p.replace('{personality}', personality)
        else:
            p = ''
            
        description = self.description
        description = description.replace('{lovers}', lovers)
        description = description.replace('{brief}', brief)
        description = description.replace('{system_role}', system_role)
        description = description.replace('{mod}', mod)
        description = description.replace('{mission}', mission)

        role = self.role
        role = role.replace('{role_name}', role_name)

        goals = self.goals
        goals = goals.replace('{user_name}', user_name)
        goals = goals.replace('{hm_set}', hm_set)
        goals = goals.replace('{hm_sex}', hm_sex)
        goals = goals.replace('{memory}', memory)
        goals = goals.replace('{role_name}', role_name)
        goals = goals.replace('{ai_sex}', ai_sex)
        
        profile = self.profile
        profile = profile.replace('{language}', language)
        profile = profile.replace('{personality}', p)
        profile = profile.replace('{description}', description)
        
        action_string = self.action_m if action else self.action_s

        system = role + profile + goals + action_string


        few_shot = exam_conv + few_shot
        if few_shot != '':
            system += self.few_shot.replace('{few_shot}', few_shot)
        
        system += self.greeting.replace('{greeting}', greeting)
        system += f'Now, start the conversation. \n'
        return system.replace(f'[{role_name}]', role_name).replace('[User]', 'User').replace('\n\n', '\n')


if __name__ == '__main__':
    min_sys = MinSystem0220()
    print(min_sys.build_system('', '', '', '', '', '', ''))



