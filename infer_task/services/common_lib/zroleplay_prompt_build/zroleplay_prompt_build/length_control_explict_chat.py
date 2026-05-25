#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import copy

class SystemLengthControllerExplict(object):
    def __init__(self) -> None:
        '''
            1. 如果len(角色背景+示例对话) > 1600, 而len(角色背景) <= 1600，只保留角色背景.
            2. 如果len(角色背景+示例对话) > 1600, 而len(角色背景) > 1600，只保留 1600 截断后的角色背景.
            这里由于模板长度约为200, 长度限制改为1400
            
            2024.03.01更新: 加入history_summary, 在history_summary token数小于200的情况下，优先截断background
            2025.07.02更新: 如果使用history_summary, 长度限制改为2400, 否则仍然为1400
        '''
        self.total_tokens_limit = 1400
        self.total_tokens_limit_using_history_summary = 2400
        self.history_summary_tokens_limit = 1200
        self.preset_sub_fields = {
                "Character_Information": ["Name", "Nickname", "Age", "Gender", "Sexual_orientation", "Appearance", "Personality", "Identity", "Likes", "Residence", "Other_important_information"],
                "Character_Social_Relations_with_User": ["Name", "Relationship_with_user", "Attitude_toward_user", "Level_of_affection_for_user"],
                "Tasks_Commands_Agreements": ["Location", "Participants", "Description", "Proposed_by", "Status"],
                "Important_Historical_Events": ["Location", "Time", "Participants", "Event_description"],
                "Important_Items": ["Owner", "Item_name", "Item_description", "Important_reason"],
                "Current_Scene": ["Location", "Characters"],
                "User_Information": ["Name", "Nickname", "Age", "Gender", "Sexual_orientation", "Appearance", "Personality", "Identity", "Likes", "Residence", "Other_important_information"]
        }
        self.truncate_fields = {
                "Character_Information": ["Other_important_information", 250],
                "Character_Social_Relations_with_User": ["Relationship_with_user", 100],
                "Tasks_Commands_Agreements": ["Description", 127],
                "Important_Historical_Events": ["Event_description", 127],
                "Important_Items": ["Important_reason", 127],
                "User_Information": ["Other_important_information", 250]
        }

    
    def _truncate_text(self, one_text=None, tokenizer=None, token_limit=None):
        if one_text == "": return one_text
        text_tokens = tokenizer.encode(one_text)
        if len(text_tokens) > token_limit:
            return tokenizer.decode(text_tokens[1: token_limit])
        return one_text
    
    def _compute_tokens(self, items=None):
        token_num = 0
        for one_item in items:
            token_num += one_item.get("len_tokens", 0)
            # token_num += 1
        return token_num
    
    def _get_sort_key(self, item_dic=None):
        try:
            return int(item_dic.get("item_id", 1))
        except Exception as error:
            return item_dic.get("item_id", '1')
        
    def _select_history_events(self, history_events=None, part_len=None, select_num=3):
        if not history_events: return [], part_len
        # history_events = sorted(history_events, key=lambda x:int(x[sort_key]), reverse=True)
        if len(history_events) <= select_num:
            select_history_events = copy.deepcopy(history_events)
        else:
            select_history_events = copy.deepcopy(history_events[:select_num])
        select_history_events = sorted(select_history_events, key=lambda x:self._get_sort_key(x))
        token_num = self._compute_tokens(select_history_events)
        token_num += part_len
        return select_history_events, token_num
    
    def _select_character_infos(self, character_infos=None, part_len=None, select_num=1):
        if not character_infos: return [], part_len
        # character_infos = sorted(character_infos, key=lambda x:int(self._get_items_len(x.get("sub_items", {}))), reverse=True)
        if len(character_infos) <= select_num:
            select_character_infos = copy.deepcopy(character_infos)
        else:
            select_character_infos = copy.deepcopy(character_infos[:select_num])
        select_character_infos = sorted(select_character_infos, key=lambda x:self._get_sort_key(x))
        token_num = self._compute_tokens(select_character_infos)
        token_num += part_len
        return select_character_infos, token_num
    
    def _select_character_social_relations(self, selected_character_infos=None, character_social_relations=None, part_len=None, select_num=1):
        if not character_social_relations: return [], part_len
        if not selected_character_infos: return [], part_len
        selected_character_social_relations = []
        for one_rel in character_social_relations:
            for one_char in selected_character_infos:
                if one_char.get("Name", "") == one_rel.get("Name", ""):
                    selected_character_social_relations.append(one_rel)
                    break
        if not selected_character_social_relations: return [], part_len
        if len(selected_character_social_relations) <= select_num:
            selected_character_social_relations = copy.deepcopy(selected_character_social_relations)
        else:
            selected_character_social_relations = copy.deepcopy(selected_character_social_relations[:select_num])
        selected_character_social_relations = sorted(selected_character_social_relations, key=lambda x:self._get_sort_key(x))
        token_num = self._compute_tokens(selected_character_social_relations)
        token_num += part_len
        return selected_character_social_relations, token_num
    
    def _select_task_commands_agreements(self, task_commands_agreements=None, part_len=None, select_num=3):
        if not task_commands_agreements: return [], part_len
        # task_commands_agreements = sorted(task_commands_agreements, key=lambda x:int(x[sort_key]), reverse=True)
        if len(task_commands_agreements) <= select_num:
            select_task_commands_agreements = copy.deepcopy(task_commands_agreements)
        else:
            select_task_commands_agreements = copy.deepcopy(task_commands_agreements[:select_num])
        select_task_commands_agreements = sorted(select_task_commands_agreements, key=lambda x:self._get_sort_key(x))
        token_num = self._compute_tokens(select_task_commands_agreements)
        token_num += part_len
        return select_task_commands_agreements, token_num
    
    def _select_important_items(self, important_items=None, part_len=None, select_num=3):
        if not important_items: return [], part_len
        # important_items = sorted(important_items, key=lambda x:int(x[sort_key]), reverse=True)
        if len(important_items) <= select_num:
            select_important_items = copy.deepcopy(important_items)
        else:
            select_important_items = copy.deepcopy(important_items[:select_num])
        select_important_items = sorted(select_important_items, key=lambda x:self._get_sort_key(x))
        token_num = self._compute_tokens(select_important_items)
        token_num += part_len
        return select_important_items, token_num
    
    
    def _truncate_one_item(self, one_item=None, sub_item_key=None, tokenizer=None, truncate_token_num=None):
        if "sub_items" not in one_item: one_item["sub_items"] = {}
        item_text = one_item["sub_items"].get(sub_item_key, "")
        truncate_Important_reason = self._truncate_text(one_text=item_text, tokenizer=tokenizer, token_limit=truncate_token_num)
        if truncate_Important_reason != "": one_item["sub_items"][sub_item_key] = truncate_Important_reason
        return one_item
        
    def _organized_one_item_memory(self, one_item=None, part_name=None):
        if "sub_items" not in one_item: one_item["sub_items"] = {}
        sub_items = one_item["sub_items"]
        item_id = one_item.get("item_id", 1)
        one_item_str = f"[{item_id}] "
        if part_name in self.preset_sub_fields:
            for one_sub_name in self.preset_sub_fields[part_name]:
                if one_sub_name not in sub_items: continue
                one_item_str += "{{" + one_sub_name+ ": "
                one_item_str += sub_items[one_sub_name].strip("\n \t")
                one_item_str += "}}, "
            one_item_str = one_item_str.strip(", \t\n")
        return one_item_str
    
    def _get_part_infos(self, history_summary=None, part_name=None, is_compute_token=False):
        token_num = 0
        part_len = history_summary.get(part_name, {}).get("len_part_tokens", 0)
        items = history_summary.get(part_name, {}).get("items", [])
        if is_compute_token is True: 
            token_num = part_len + 1
            for one_item in items:
                token_num += one_item.get("len_tokens", 0)
                token_num += 1
        return part_len, items, token_num
                
    # memory组织：
    def _organized_memory(self, history_summary=None):
        if not history_summary: return ""
        if history_summary in ("[]", "{}"): return ""
        if isinstance(history_summary, str):
            try:
                memory_obj = json.loads(history_summary)
                if not isinstance(memory_obj, list): return history_summary
            except Exception as error:
                return history_summary
        else:
            memory_obj = history_summary
        final_str = ""
        for one_part in memory_obj:
            if one_part.get("memory_top_part_name", None) is None: continue
            part_name = one_part["memory_top_part_name"]
            items = one_part.get("items", [])
            if not items: continue
            final_str += f"[{part_name}]\n"
            # items = sorted(items, key=lambda x: int(x["item_id"]))
            for one_item in items:
                one_item_text = one_item.get("one_item_text", "")
                if one_item_text == "": continue                
                final_str += one_item_text + "\n"
            final_str += "\n"
        return final_str
    
    def _get_all_memory_modules(self, history_summary=None, character_info_num=1, character_rel_num=1, events_num=3, item_num=0, task_num=0):
        final_token_nums = 0
        new_history_summary = []
        _, items, current_token_num = self._get_part_infos(history_summary=history_summary, part_name="Current_Scene", is_compute_token=True)
        final_token_nums += current_token_num
        new_history_summary.append({"memory_top_part_name": "Current_Scene", "items": items})
        
        part_len, items, _ = self._get_part_infos(history_summary=history_summary, part_name="User_Information")
        user_infos, current_token_num = self._select_character_infos(character_infos=items, select_num=1, part_len=part_len)
        final_token_nums += current_token_num
        new_history_summary.append({"memory_top_part_name": "User_Information", "items": user_infos})
        
        if character_info_num > 0:
            part_len, items, _ = self._get_part_infos(history_summary=history_summary, part_name="Character_Information")
            character_infos, current_token_num = self._select_character_infos(character_infos=items, select_num=character_info_num, part_len=part_len)
            final_token_nums += current_token_num
            new_history_summary.append({"memory_top_part_name": "Character_Information", "items": character_infos})
        if character_rel_num > 0:
            part_len, items, _ = self._get_part_infos(history_summary=history_summary, part_name="Character_Social_Relations_with_User")
            character_rels, current_token_num = self._select_character_social_relations(selected_character_infos=character_infos, character_social_relations=items, select_num=character_rel_num,part_len=part_len)
            final_token_nums += current_token_num
            new_history_summary.append({"memory_top_part_name": "Character_Social_Relations_with_User", "items": character_rels})
        if task_num > 0:
            part_len, items, _ = self._get_part_infos(history_summary=history_summary, part_name="Tasks_Commands_Agreements")
            task_infos, current_token_num = self._select_task_commands_agreements(task_commands_agreements=items, select_num=task_num, part_len=part_len)
            final_token_nums += current_token_num
            new_history_summary.append({"memory_top_part_name": "Tasks_Commands_Agreements", "items": task_infos})
        if events_num > 0:
            part_len, items, _ = self._get_part_infos(history_summary=history_summary, part_name="Important_Historical_Events")
            events_infos, current_token_num = self._select_history_events(history_events=items, select_num=events_num, part_len=part_len)
            final_token_nums += current_token_num
            new_history_summary.append({"memory_top_part_name": "Important_Historical_Events", "items": events_infos})
        if item_num > 0:
            part_len, items, _ = self._get_part_infos(history_summary=history_summary, part_name="Important_Items")
            item_infos, current_token_num = self._select_important_items(important_items=items, select_num=item_num, part_len=part_len)
            final_token_nums += current_token_num
            new_history_summary.append({"memory_top_part_name": "Important_Items", "items": item_infos})
        return new_history_summary, final_token_nums
    
    
    def _judge_valid_memory(self, len_system_role=None, len_system_role_m=None, len_few_short=None, history_summary=None, prompt_len=None, select_num_dic=None):
        full1_summary, final_token_nums = self._get_all_memory_modules(history_summary=history_summary, character_info_num=select_num_dic.get("character_info_num", 1), character_rel_num=select_num_dic.get("character_rel_num", 1), events_num=select_num_dic.get("events_num", 3), item_num=select_num_dic.get("item_num", 0), task_num=select_num_dic.get("task_num", 0))
        if final_token_nums > prompt_len - min(300, len_system_role + len_system_role_m):
            return None, False, False, 0, 0, final_token_nums
        # print(f"final_token_nums={final_token_nums}")
        if len_system_role + len_system_role_m + len_few_short + final_token_nums <= prompt_len:
            return full1_summary, True, True, len_system_role, len_system_role_m, final_token_nums
        if len_system_role + len_system_role_m + final_token_nums <= prompt_len:
            return full1_summary, True, False, len_system_role, len_system_role_m, final_token_nums
        else:
            cut_len = prompt_len - final_token_nums
            if len_system_role_m <= 5:
                return full1_summary, True, False, cut_len, 0, final_token_nums
            elif len_system_role <= 5:
                return full1_summary, True, False, 0, cut_len, final_token_nums
            else:
                len_ratio = float(len_system_role) / max(1.0, len_system_role+len_system_role_m)
                if len_ratio < 0: len_ratio = 0.0
                return full1_summary, True, False, int(cut_len*len_ratio), int(cut_len*(1-len_ratio)), final_token_nums
        
    def _increate_one_part_memory(self, history_summary=None, part_key=None, select_num_dic=None, select_key=None, len_system_role=None, len_system_rolem=None, len_fewshort=None, prompt_len=None, limit_num=None):
        final_select_info_list = None
        part_list = history_summary.get(part_key, {}).get("items", [])
        len_part = len(part_list)
        origin_select_num = select_num_dic.get(select_key, 1)
        if limit_num is not None: len_part = min(limit_num, len_part)
        is_final_valid = True
        if len_part > origin_select_num:
            for idx in range(origin_select_num+1, len_part+1):
                select_num_dic[select_key] = idx
                memory_json_list, is_valid, is_retain_fewshort, system_role_cut_len, system_rolem_cut_len, final_token_nums = self._judge_valid_memory(len_system_role=len_system_role, len_system_role_m=len_system_rolem, len_few_short=len_fewshort, history_summary=history_summary, prompt_len=prompt_len, select_num_dic=select_num_dic)
                if is_valid is True:
                    final_select_info_list = [copy.deepcopy(memory_json_list), is_valid, is_retain_fewshort, system_role_cut_len, system_rolem_cut_len, final_token_nums]
                else:
                    is_final_valid = False
                    break
        return final_select_info_list, is_final_valid, select_num_dic
    
    def _return_final_result(self, system_role=None, system_role_m=None, few_shot=None, is_retain_fewshort=False, system_role_cut_num=None, system_rolem_cut_num=None, memory_json_list=None, tokenizer=None, system_role_tokens=None, system_role_m_tokens=None, few_shot_tokens=None, final_token_nums=None):
        if system_role_cut_num <= 0:
            system_role = ""
        else:
            if system_role_cut_num < len(system_role_tokens) - 2:
                system_role = tokenizer.decode(system_role_tokens[1: system_role_cut_num])
        if system_rolem_cut_num <= 0:
            system_role_m = ""
        else:
            if system_rolem_cut_num < len(system_role_m_tokens) - 2:
                system_role_m = tokenizer.decode(system_role_m_tokens[1: system_rolem_cut_num])
        if is_retain_fewshort is False: 
            # length_control_explict.py("few_shot=", few_shot)
            few_shot = ""
        memory_str = self._organized_memory(memory_json_list)
        # print("tokens: ", len(tokenizer.encode(system_role)), len(tokenizer.encode(system_role_m)), len(tokenizer.encode(few_shot)), len(tokenizer.encode(memory_str)), len(system_role_tokens)+len(system_role_m_tokens)+len(few_shot_tokens)+len(tokenizer.encode(memory_str)), final_token_nums, system_role_cut_num, system_rolem_cut_num, len(system_role_tokens), len(system_role_m_tokens))
        return system_role, system_role_m, few_shot, memory_str
    
    def _get_real_token_num(self, tokenizer=None, one_text=None):
        current_tokens = tokenizer.encode(f"{one_text}\n")
        len_tokens = len(current_tokens)
        # print(tokenizer.bos_token_id, tokenizer.eos_token_id)
        if current_tokens:
            try:
                # print(xxxx)
                if current_tokens[0] == tokenizer.bos_token_id:
                    len_tokens -= 1
                if current_tokens[-1] == tokenizer.eos_token_id:
                    len_tokens -= 1
            except Exception as error:
                pass
        return len_tokens
    
    def _get_update_time(self, one_item=None):
        if "updateTime" in one_item:
            if str(one_item["updateTime"]).isdigit():
                return int(one_item["updateTime"])
            else:
                return one_item["updateTime"]
        elif "update_time" in one_item:
            if str(one_item["update_time"]).isdigit():
                return int(one_item["update_time"])
            else:
                return one_item["update_time"]
        elif "item_id" in one_item:
            if str(one_item["item_id"]).isdigit():
                return int(one_item["item_id"])
            return one_item["item_id"]
        elif "itemId" in one_item:
            if str(one_item["itemId"]).isdigit():
                return int(one_item["itemId"])
            return one_item["itemId"]
        return 1
                
    
    def control_length(self, system_role, system_role_m, few_shot, history_summary, tokenizer, max_model_length):
        max_model_length = int(max_model_length)
        if history_summary == "":
            return self._truncate_text(system_role, tokenizer=tokenizer, token_limit=600), self._truncate_text(system_role_m, tokenizer=tokenizer, token_limit=600), "", ""
        system_role_tokens = tokenizer.encode(system_role)
        system_role_m_tokens = tokenizer.encode(system_role_m)
        few_shot_tokens = tokenizer.encode(few_shot)
        len_system_role = len(system_role_tokens)
        len_system_rolem = len(system_role_m_tokens)
        len_fewshort = len(few_shot_tokens)
        if isinstance(history_summary, str):
            history_summary_obj = json.loads(history_summary)
        else:
            history_summary_obj = history_summary
        new_history_summary_dic = {}
        for one_part in history_summary_obj:
            if "memory_top_part_name" not in one_part: continue
            part_name = one_part["memory_top_part_name"]
            if part_name not in self.preset_sub_fields: continue
            items = one_part.get("items", [])
            if not items: continue
            new_items, item_idx = [], 0
            for one_item in items:
                if "sub_items" not in one_item: continue
                new_sub_items, all_null = {}, True
                for one_subkey, one_subv in one_item["sub_items"].items():
                    one_subv = one_subv.strip("\n \t")
                    if one_subv == "": continue
                    new_sub_items[one_subkey] = one_subv
                    all_null = False
                if all_null is True: continue
                if all_null is False: one_item["sub_items"] = new_sub_items
                if part_name in self.truncate_fields:
                    one_item = self._truncate_one_item(one_item=one_item, sub_item_key=self.truncate_fields[part_name][0], tokenizer=tokenizer, truncate_token_num=self.truncate_fields[part_name][1])
                item_idx += 1
                item_id = one_item.get("item_id", None)
                if (item_id is None) or (item_id == ""): item_id = item_idx
                item_id = str(item_id)
                one_item["item_id"] = item_id
                one_item_text = self._organized_one_item_memory(one_item=one_item, part_name=part_name)
                len_tokens = self._get_real_token_num(tokenizer=tokenizer, one_text=one_item_text)
                # print(f"{one_item_text}\t{len_tokens}")
                new_items.append({"item_id": item_id, "len_tokens": len_tokens, "one_item_text": one_item_text, "updateTime": self._get_update_time(one_item=one_item), "Name": one_item.get("Name", "")})
            if new_items:
                if part_name != "Character_Information":
                    new_items = sorted(new_items, key=lambda x:self._get_update_time(one_item=x), reverse=True)
                else:
                    new_items = sorted(new_items, key=lambda x:int(len(x["one_item_text"])), reverse=True)
                len_part_tokens = self._get_real_token_num(tokenizer=tokenizer, one_text=f"[{part_name}]\n")
                new_history_summary_dic[part_name] = {"len_part_tokens": len_part_tokens, "items": new_items}
        # print("NEW_HISTORY_SUMMARY_DIC=", new_history_summary_dic)
        if not new_history_summary_dic:
            return self._truncate_text(system_role, tokenizer=tokenizer, token_limit=600), self._truncate_text(system_role_m, tokenizer=tokenizer, token_limit=600), "", ""
        prompt_len = int(float(max_model_length)/4096 * 2400)
        final_select_info_list = []
        select_num_dic = {"character_info_num": 3, "character_rel_num": 3, "events_num": 3, "item_num": 3, "task_num": 3}
        memory_json_list, is_valid, is_retain_fewshort, system_role_cut_len, system_rolem_cut_len, final_token_nums = self._judge_valid_memory(len_system_role=len_system_role, len_system_role_m=len_system_rolem, len_few_short=len_fewshort, history_summary=new_history_summary_dic, prompt_len=prompt_len, select_num_dic=select_num_dic)
        if is_valid is True:
            final_select_info_list = [copy.deepcopy(memory_json_list), is_valid, is_retain_fewshort, system_role_cut_len, system_rolem_cut_len, final_token_nums]
            for one_ele in (["Important_Historical_Events", "events_num"], ["Character_Information", "character_info_num"], ["Character_Social_Relations_with_User", "character_rel_num"], ["Important_Items", "item_num"], ["Tasks_Commands_Agreements", "task_num"],):
                tmp_final_select_info_list, is_final_valid, select_num_dic = self._increate_one_part_memory(history_summary=new_history_summary_dic, part_key=one_ele[0], select_num_dic=select_num_dic, select_key=one_ele[1], len_system_role=len_system_role, len_system_rolem=len_system_rolem, len_fewshort=len_fewshort, prompt_len=prompt_len)
                if tmp_final_select_info_list: final_select_info_list = tmp_final_select_info_list
                # print(one_ele, is_final_valid, select_num_dic)
                if is_final_valid is False:
                    return self._return_final_result(system_role=system_role, system_role_m=system_role_m, few_shot=few_shot, is_retain_fewshort=final_select_info_list[2], system_role_cut_num=final_select_info_list[3], system_rolem_cut_num=final_select_info_list[4], memory_json_list=final_select_info_list[0], tokenizer=tokenizer, system_role_m_tokens=system_role_m_tokens, system_role_tokens=system_role_tokens, few_shot_tokens=few_shot_tokens, final_token_nums=final_select_info_list[5])
            return self._return_final_result(system_role=system_role, system_role_m=system_role_m, few_shot=few_shot, is_retain_fewshort=final_select_info_list[2], system_role_cut_num=final_select_info_list[3], system_rolem_cut_num=final_select_info_list[4], memory_json_list=final_select_info_list[0], tokenizer=tokenizer, system_role_m_tokens=system_role_m_tokens, system_role_tokens=system_role_tokens, few_shot_tokens=few_shot_tokens, final_token_nums=final_select_info_list[5])
        else:
            select_num_dic = {"character_info_num": 1, "character_rel_num": 1, "events_num": 3, "item_num": 0, "task_num": 0}
            memory_json_list, is_valid, is_retain_fewshort, system_role_cut_len, system_rolem_cut_len, final_token_nums = self._judge_valid_memory(len_system_role=len_system_role, len_system_role_m=len_system_rolem, len_few_short=len_fewshort, history_summary=new_history_summary_dic, prompt_len=prompt_len, select_num_dic=select_num_dic)
            if is_valid is True:
                final_select_info_list = [copy.deepcopy(memory_json_list), is_valid, is_retain_fewshort, system_role_cut_len, system_rolem_cut_len, final_token_nums]
                for one_ele in (["Character_Information", "character_info_num"], ["Character_Social_Relations_with_User", "character_rel_num"], ["Important_Items", "item_num"], ["Tasks_Commands_Agreements", "task_num"],):
                    tmp_final_select_info_list, is_final_valid, select_num_dic = self._increate_one_part_memory(history_summary=new_history_summary_dic, part_key=one_ele[0], select_num_dic=select_num_dic, select_key=one_ele[1], len_system_role=len_system_role, len_system_rolem=len_system_rolem, len_fewshort=len_fewshort, prompt_len=prompt_len, limit_num=3)
                    if tmp_final_select_info_list: final_select_info_list = tmp_final_select_info_list
                    if is_final_valid is False:
                        return self._return_final_result(system_role=system_role, system_role_m=system_role_m, few_shot=few_shot, is_retain_fewshort=final_select_info_list[2], system_role_cut_num=final_select_info_list[3], system_rolem_cut_num=final_select_info_list[4], memory_json_list=final_select_info_list[0], tokenizer=tokenizer, system_role_m_tokens=system_role_m_tokens, system_role_tokens=system_role_tokens, few_shot_tokens=few_shot_tokens, final_token_nums=final_select_info_list[5])
                return self._return_final_result(system_role=system_role, system_role_m=system_role_m, few_shot=few_shot, is_retain_fewshort=final_select_info_list[2], system_role_cut_num=final_select_info_list[3], system_rolem_cut_num=final_select_info_list[4], memory_json_list=final_select_info_list[0], tokenizer=tokenizer, system_role_m_tokens=system_role_m_tokens, system_role_tokens=system_role_tokens, few_shot_tokens=few_shot_tokens, final_token_nums=final_select_info_list[5])
            else:
                memory_str = self._organized_memory(memory_json_list)
                return self._truncate_text(system_role, tokenizer=tokenizer, token_limit=600), self._truncate_text(system_role_m, tokenizer=tokenizer, token_limit=600), "", self._truncate_text(memory_str, tokenizer=tokenizer, token_limit=1200)