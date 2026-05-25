import json
import os
import copy

from .build_prompt import PromptBuilder
from .length_control_explict import SystemLengthControllerExplict


slc_explict = SystemLengthControllerExplict()

base_dir = os.path.dirname(__file__)
prompts_templates_dir = os.path.join(base_dir, 'data', 'memory_profile_prompts_templates')

class MemoryProfilePromptsManagerV0(object):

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


class MemoryProfilePromptsManagerExplicit(object):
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


class MemoryProfilePromptBuilderV0(object):
    def __init__(self, prompts_name='memory_profile_v1', max_input_token_cnt=10000):
        self.base_pb = PromptBuilder()
        self.prompts_name = prompts_name
        self.prompts_manager = MemoryProfilePromptsManagerV0()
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


class MemoryProfilePromptBuilderExplicit(object):
    def __init__(self, prompts_name='new_memory', init_prompt_filename=None, current_prompt_filename=None, max_input_token_cnt=10000):
        self.base_pb = PromptBuilder()
        self.prompts_name = prompts_name
        self.init_prompt_filename = init_prompt_filename
        self.current_prompt_filename = current_prompt_filename
        self.prompts_manager = MemoryProfilePromptsManagerExplicit()
        self.max_input_token_cnt = max_input_token_cnt
        self.gender_map = {'1': "male", "2": "female", "3": "undefined", "0": "unknown", "-1": "unknown", "other": "unknown"}
        self.preset_sub_fields = {
                "Character_Information": ["Name", "Nickname", "Age", "Gender", "Sexual_orientation", "Appearance", "Personality", "Identity", "Likes", "Residence", "Other_important_information"],
                "Character_Social_Relations_with_User": ["Name", "Relationship_with_user", "Attitude_toward_user", "Level_of_affection_for_user"],
                "Tasks_Commands_Agreements": ["Location", "Participants", "Description", "Proposed_by", "Status"],
                "Important_Historical_Events": ["Location", "Time", "Participants", "Event_description"],
                "Important_Items": ["Owner", "Item_name", "Item_description", "Important_reason"],
                "Current_Scene": ["Location", "Characters"],
                "User_Information": ["Name", "Nickname", "Age", "Gender", "Sexual_orientation", "Appearance", "Personality", "Identity", "Likes", "Residence", "Other_important_information"]
        }
        self.preset_fields = {
          "Current_Scene": [
             {"item_id": 1, "content": "", "type_id": 1}
         ],
         "User_Information": [
             {"item_id": 1, "content": "", "type_id": 1}
         ],
         "Character_Information": [
             {"item_id": 1, "content": "", "type_id": 1}
         ],
         "Character_Social_Relations_with_User": [
             {"item_id": 1, "content": "", "type_id": 1}
         ],
         "Tasks_Commands_Agreements": [
             {"item_id": 1, "content": "", "type_id": 1}
         ],
         "Important_Historical_Events": [
            {"item_id": 1, "content":"", "type_id": 1}
        ],
         "Important_Items": [
            {"item_id": 1, "content": "", "type_id": 1}
        ]
        }
        self.lang_id2str = {1: 'French', 2: 'German', 3: 'Spanish', 4: 'Chinese', 5: 'English', 6: 'Philippine', 7: 'Italian', 8: 'Portuguese', 9: 'Malay', 10: 'Indonesian', 11: 'Vietnamese', 12: 'Japanese', 13: 'Traditional Chinese', 14: 'Russian', 15: "Korean", 16: "Turkish", 17: "Dutch", 18: "Danish", 19: "Norwegian", 20: "Swedish", 21: "Arabic"}

    def get_gender_str(self, gender):
        if gender == 1:
            return 'male'
        elif gender == 2:
            return 'female'
        elif gender == 3:
            return 'undefined'
        else:
            return ''

    def _extract_content(self, x):
        base_content = ''
        if 'content' in x:
            base_content = x['content']
        if 'message' in x:
            base_content = x['message']
        return base_content
    
    # 这里还是使用json格式比较好
    def extract_memory_profile(self, memory_profile):
        user_name, user_gender = None, None
        for one_part in memory_profile:
            if one_part.get("memory_top_part_name", None) is None: continue
            if one_part["memory_top_part_name"] == "User_Information":
                if one_part.get("items", None) is None: continue
                for one_item in one_part["items"]:
                    sub_items = one_item.get("sub_items", None)
                    if sub_items is None: continue
                    if len(sub_items["Name"]) > 0:
                        user_name = sub_items["Name"]
                    if len(sub_items["Gender"]) > 0:
                        user_gender = sub_items["Gender"]
        return user_name, user_gender
                        

    def restore_system(self, system):
        system = system.replace('[ZRolePlayLeft]', '{')
        system = system.replace('[ZRolePlayRight]', '}')
        return system
        
    def _organized_dialogue(self, messages=None, role_name=None, user_name=None):
        final_str = ""
        if messages == "": return ""
        if isinstance(messages, str): messages = json.loads(messages)
        for one_msg in messages:
            if "content" in one_msg:
                content = one_msg["content"]
            elif "message" in one_msg:
                content = one_msg["message"]
            elif "text" in one_msg:
                content = one_msg["text"]
            role = one_msg["role"]
            if role in ("[AI]", "Assistant", "ASSISTANT", "[ASSISTANT]", "assistant", "[Assistant]", "[assistant]", "[system]", "[System]", "system", "System", "AI"):
                role = role_name
            elif role in ("[HM]", "User", "user", "[User]", "[user]", "HM", "[USER]", "USER"):
                role = user_name
            role = "{" + role + "}: "
            final_str += role + content + "\n"
        return final_str.strip("\n \t")
    
    def _organized_memory(self, memory_obj=None):
        if memory_obj == "": return ""
        if isinstance(memory_obj, str): memory_obj = json.loads(memory_obj)
        final_str = ""
        user_name = None
        for one_part in memory_obj:
            if one_part.get("memory_top_part_name", None) is None: continue
            part_name = one_part["memory_top_part_name"]
            if part_name == "User_Information":
                if one_part.get("items", None) is None: continue
                for one_item in one_part["items"]:
                    for one_sub, one_subv in one_item.get("sub_items", {}).items():
                        if one_sub == "Name" and one_subv.strip("\n\t ")!="": user_name = one_subv
            final_str += f"[{part_name}]\n"
            items = one_part["items"]
            # items = sorted(items, key=lambda x: int(x["item_id"]))
            for one_item in items:
                if "sub_items" not in one_item:
                    # logger.info(json.dumps(memory_obj, ensure_ascii=False, indent=2))
                    # logger.info(one_item)
                    one_item["sub_items"] = {}
                # assert "sub_items" in one_item
                item_id = one_item.get("item_id", 1)
                one_item_str = f"[{item_id}] "
                if part_name in self.preset_sub_fields:
                    for one_sub_name in self.preset_sub_fields[part_name]:
                        one_item_str += "{{" + one_sub_name+ ": "
                        if one_sub_name in one_item["sub_items"]:
                            one_item_str += one_item["sub_items"][one_sub_name].strip("\n \t")
                        one_item_str += "}}, "
                    one_item_str = one_item_str.strip(", \t\n")
                else:
                    for one_sub_name, one_subv in one_item["sub_items"].items():
                        one_item_str += "{{" + one_sub_name + ": " + one_subv.strip("\n \t") + "}}, "
                    one_item_str = one_item_str.strip(", \t\n")
                final_str += one_item_str + "\n"
            final_str += "\n"
        # final_str = final_str.replace("{user}", user_name)
        return final_str

    def get_history_current_dialogs_memory(self, messages=None, greeting=None):
        len_msg = len(messages)
        if len_msg == 0: 
            messages = [{"role": "assistant", "content": ""}]
            len_msg = 1
        last_nosummary = len_msg-1
        while (last_nosummary >= 0) and (messages[last_nosummary].get("history_summary", None) in (None, "")):
            last_nosummary -= 1
        if last_nosummary < 0: last_nosummary = 0
        if messages[last_nosummary].get("history_summary", None):
            if last_nosummary + 1 >= len_msg:
                current_dialogs = [messages[last_nosummary]]
            else:
                current_dialogs = messages[last_nosummary+1:]
            start_idx = max(last_nosummary-21, 0)
            end_idx = min(last_nosummary+1, len_msg)
            history_dialogs = messages[start_idx: end_idx]
            return history_dialogs, current_dialogs, messages[last_nosummary].get("history_summary", None)
        else:
            assert last_nosummary == 0
            current_dialogs = messages
            return None, current_dialogs, None
    
    def _fill_all_prompt_template(self, info_dict=None, prompt_template=None, memory_obj=None, history_dialogs=None, current_dialogs=None, greetings=None):
        prompt = copy.deepcopy(prompt_template)
        if isinstance(info_dict, str):
            info_dict = json.loads(info_dict)
        user_gender = info_dict.get('user_gender', -1)
        user_gender = str(user_gender)
        memory_gender = str(info_dict.get('memory_gender', -1))
        if memory_gender in ("1", "2", "3"):
            user_gender = str(memory_gender)
        if str(user_gender) in ("1", "2", "0", "3", "-1", "other"):
            user_gender = self.gender_map.get(str(user_gender), "unknown")
        scene_gender = info_dict.get("sex", 0)
        if str(scene_gender) in ("1", "2", "0", "3", "-1", "other"):
            scene_gender = self.gender_map.get(str(scene_gender), "unknown")
        user_name = info_dict.get("memory_name", "")
        if user_name == "":
            user_name = info_dict.get("user_name", "")
        if user_name == "": user_name = "User"
        scene_name = info_dict['role_name']
        brief = info_dict['brief']
        if len(brief) > 2000: brief = brief[:2000]
        memory_relation_desc = info_dict.get("memory_relation_desc", "")
        if len(memory_relation_desc) > 2000: memory_relation_desc = memory_relation_desc[:2000]
        system_role = info_dict['system_role'][:2000]
        prompt = prompt.replace("{user_name}", user_name)
        prompt = prompt.replace("{user_gender}", user_gender)
        prompt = prompt.replace("{user_additional_information}", memory_relation_desc)
        prompt = prompt.replace("{scene_name}", scene_name)
        prompt = prompt.replace("{scene_gender}", scene_gender)
        prompt = prompt.replace("{brief}", brief)
        prompt = prompt.replace("{system_role}", system_role)
        tmp_greeting_str = self._organized_dialogue(messages=greetings, role_name=scene_name, user_name=user_name)
        prompt = prompt.replace("{greeting}", tmp_greeting_str)
        if memory_obj is not None:
            # memory_final = self._organized_memory(memory_obj)
            memory_final = memory_obj
            prompt = prompt.replace("{memory}", memory_final)
        prompt = prompt.replace("{language}", self.lang_id2str[int(info_dict['lang_id'])])
        if history_dialogs is not None:
            history_dialog = self._organized_dialogue(messages=history_dialogs, role_name=scene_name, user_name=user_name)
            prompt = prompt.replace("{history_dialog}", history_dialog)
        if current_dialogs is not None:
            current_dialog = self._organized_dialogue(messages=current_dialogs, role_name=scene_name, user_name=user_name)
            prompt = prompt.replace("{current_dialog}", current_dialog)
        prompt = prompt.replace("{conversation_example}", info_dict.get("few_shot", ""))
        return prompt.strip("\n \t")
    
    
    def get_prompts(self, **kwargs):
        # tokenizer = kwargs['tokenizer']
        info_dict, role_name, greeting, messages_2 = self.base_pb.build_infos(**kwargs)
        language = info_dict['lang_id']
        messages = kwargs['messages']
        tokenizer = kwargs.get('tokenizer', None)
        history_dialogs_tokennum, current_dialogs_tokennum = 0, 0
        history_dialogs, current_dialogs, history_summary = self.get_history_current_dialogs_memory(messages=messages)
        if history_dialogs is None:
            assert history_summary is None
            # base_prompt = self.prompts_manager.get_prompts_template("init_memory_persona.prompt", lang_id=language)
            base_prompt = self.prompts_manager.get_prompts_template(self.init_prompt_filename, lang_id=language)
            base_prompt = self._fill_all_prompt_template(info_dict=info_dict, prompt_template=base_prompt, greetings=current_dialogs)
        else:
            assert (current_dialogs is not None) and (history_summary is not None)
            if history_dialogs is not None:
                history_dialogs_str = self._organized_dialogue(history_dialogs, role_name="[ROLE]", user_name="[User]")
                if tokenizer is not None: history_dialogs_tokennum = len(tokenizer.encode(history_dialogs_str))
            if current_dialogs is not None:
                current_dialogs_str = self._organized_dialogue(current_dialogs, role_name="[ROLE]", user_name="[User]")
                if tokenizer is not None: current_dialogs_tokennum = len(tokenizer.encode(current_dialogs_str))
            # base_prompt = self.prompts_manager.get_prompts_template("update_add_memory.prompt", lang_id=language)
            base_prompt = self.prompts_manager.get_prompts_template(self.current_prompt_filename, lang_id=language)
            # if tokenizer is not None: prompt_template_tokennum = len(tokenizer.encode(base_prompt))
            prompt_template_tokennum = 1723
            if (tokenizer is not None) and history_summary != "":
                model_max_len = kwargs.get('model_max_len', 16384)
                model_max_len_final = model_max_len - history_dialogs_tokennum - current_dialogs_tokennum - prompt_template_tokennum - 5000
                _, _, _, history_summary = slc_explict.control_length("", "", "", history_summary, tokenizer, model_max_len_final)
            base_prompt = self._fill_all_prompt_template(info_dict=info_dict, prompt_template=base_prompt, memory_obj=history_summary, history_dialogs=history_dialogs, current_dialogs=current_dialogs, greetings=current_dialogs)
        return base_prompt.strip("\n \t") + "\n"


class MemoryProfilePromptBuilder(object):
    def __init__(self, prompts_name='memory_profile_v1', max_input_token_cnt=10000):
        if prompts_name == "memory_explicit":
            self.memory_prompt_obj = MemoryProfilePromptBuilderExplicit(prompts_name=prompts_name, init_prompt_filename="init_memory_persona.prompt", current_prompt_filename="update_add_memory.prompt", max_input_token_cnt=max_input_token_cnt)
        elif prompts_name == "memory_explicit_prefix":
            self.memory_prompt_obj = MemoryProfilePromptBuilderExplicit(prompts_name=prompts_name, init_prompt_filename="init_prompt4train_prefix.prompt", current_prompt_filename="update_memory_prefix.prompt", max_input_token_cnt=max_input_token_cnt)
        elif prompts_name == "memory_explicit_prefix_multilang":
            self.memory_prompt_obj = MemoryProfilePromptBuilderExplicit(prompts_name=prompts_name, init_prompt_filename="init_prompt4train_prefix_multilang.prompt", current_prompt_filename="update_memory_prefix_multilang.prompt", max_input_token_cnt=max_input_token_cnt)
        else:
            self.memory_prompt_obj = MemoryProfilePromptBuilderV0(prompts_name=prompts_name, max_input_token_cnt=max_input_token_cnt)
    
    def get_prompts(self, **kwargs):
        return self.memory_prompt_obj.get_prompts(**kwargs)
            
            
        

    
    
