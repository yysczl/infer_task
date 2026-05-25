#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json


class ZlmSystem0226(object):
    def __init__(self):
        self.version = 'zlm_system-0226'
        self.readme = '20240226 之后的zlm_system'

        self.public = 'I want you to become an expert in role playing. \nYour goal is to have a conversation with me based on the role you play. Your responses should be as natural and smooth as a real person, and have good plot advancement. \nI am #uName#, my gender is #uGender#, and my identity is #uIdentity#. \nYour name is #rName#, your gender is #rGender#, and your resume is described in #resume#. \nIn addition to dialogue, your reply can describe scenes and actions, marked with asterisks before and after. \nThe specific settings or dialogue examples of conversations is #fewShot#. \nConversations use #language# and start with #greeting#. \n'
        
        self.user_name = '#uName#: {user_name}\n'
        self.user_gender = '#uGender#: {user_gender}\n'
        self.user_identity = '#uIdentity#: {user_identity}\n'
        self.role_name = '#rName#: {role_name}\n'
        self.role_gender = '#rGender#: {role_gender}\n'
        self.resume = '#resume#: \n{resume}\n'
        self.few_shot = '#fewShot#: {few_shot}\n'
        self.language = '#language#: {language}\n'
        self.greeting = '#greeting#: {greeting}\n'
        
        self.tail = 'Now, start the conversation. \n'
        
        self.sex_map = {1: 'male', 2: 'female'}
        self.mod = 'And here is a plot with a special setting: {character_settings}{brief_m}{time_space}{plot}\n'
        self.time_space = 'Time/Space: {time_space}\n'
        self.plot = 'Plot: {plot}\n'
        self.personality = "Personality of {role_name}: {personality}\n"
        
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
        uName = self.user_name.format(user_name=user_name)
        if memory_gender in self.sex_map:
            user_gender = self.sex_map[memory_gender]
        else:
            user_gender = 'None'
        uGender = self.user_gender.format(user_gender=user_gender)
        memory_relation_desc = memory_relation_desc.replace('{user}', user_name)
        memory_relation_desc = memory_relation_desc.replace('{char}', role_name)
        
        rName = self.role_name.format(role_name=role_name)
        if sex in self.sex_map:
            role_gender = self.sex_map[sex]
        else:
            role_gender = 'None'
        rGender = self.role_gender.format(role_gender=role_gender)
        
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
        
        if env == 'mod':
            time_space = self.time_space.replace('{time_space}', time_space_m)
            plot = self.plot.replace('{plot}', system_role_m)
            
            mod = self.mod
            mod = mod.replace('{character_settings}', character_settings)
            mod = mod.replace('{brief_m}', f'{brief_m}\n')
            mod = mod.replace('{time_space}', time_space)
            mod = mod.replace('{plot}', plot)
            uIdentity = self.user_identity.format(user_identity=user_settings)
        else:
            mod = ''
            uIdentity = self.user_identity.format(user_identity='None')
        
        if env == 'memory':
            uIdentity = self.user_identity.format(user_identity=memory_relation_desc)
        else:
            uIdentity = self.user_identity.format(user_identity='None')
        
        if personality != '':
            p = self.personality
            p = p.replace('{role_name}', role_name)
            p = p.replace('{personality}', personality)
        else:
            p = ''
            
        role_resume = p + lovers + brief + system_role + mod + mission
        resume = self.resume.format(resume=role_resume)
        if few_shot != '':
            fewShot = self.few_shot.format(few_shot=few_shot)
        else:
            fewShot = self.few_shot.format(few_shot='None')
        language = self.language.format(language=language)
        greeting = self.greeting.format(greeting=greeting)
        
        system = self.public + uName + uGender + uIdentity + rName + rGender + resume + fewShot + language + greeting + self.tail
        return system.replace(f'[{role_name}]', role_name).replace('[User]', 'User').replace('\n\n', '\n')
