import json
import os
import copy
import math
import re
import Levenshtein
import syllapy
import random


# from .build_prompt import PromptBuilder


base_dir = os.path.dirname(__file__)
prompts_templates_dir = os.path.join(base_dir, 'data', 'identification_of_young_users_prompts_templates')

class BehaviorFeatures(object):
    def __init__(self):
        self.feature_function_dic = {
        "std_error": self.compute_std_error,
        "hm_len": self.get_session_hm_len,
        "hm_len_std": self.get_session_hm_len_diff,
        "hm_has_star_ratio": self.get_session_hm_text_star_ratio,
        "hm_ellipsis_ratio": self.get_session_hm_text_ellipsis_ratio,
        "hm_repeat_ratio": self.get_session_hm_text_repeat_ratio,
        "hm_wordnum_ratio": self.get_session_word_num,
        "hm_wordlen_ratio": self.get_session_word_len,
        "hm_emoji_ratio": self.get_session_emoji_message,
        "hm_samemsg_ratio": self.get_session_same_message,
        "hm_adv_ratio": self.get_session_advic,
        "hm_otherwords_ratio": self.get_session_otherword,
        "hm_syllapy_ratio": self.get_session_word_syllapy,
        "hm_punction_ratio": self.get_session_punction,
        "hm_charuplow_ratio": self.get_session_charuplow,
        "hm_midupper_ratio": self.get_session_midwordupper
    }

        self.feature_details_dic = {
        "std_error": "Standard deviation of the time interval between AI responses and user responses in user response messages",
        "hm_len": "Average length of user responses",
        "hm_len_std": "Standard deviation of user responses length",
        "hm_has_star_ratio": "The percentage of user responses containing Markdown messages",
        "hm_ellipsis_ratio": "The percentage of user responses containing ellipse messages",
        "hm_repeat_ratio": "The percentage of user responses containing repeated letters at the end",
        "hm_wordnum_ratio": "The percentage of user responses containing fewer than four words",
        "hm_wordlen_ratio": "The average length of the longest word in a user's response messages",
        "hm_emoji_ratio": "The percentage of user responses containing emojis",
        "hm_samemsg_ratio": "The percentage of similar messages in user responses",
        "hm_adv_ratio": "The percentage of user responses containing adverbs, adjectives, and conjunctions",
        "hm_otherwords_ratio": "The percentage of user responses containing pronouns",
        "hm_syllapy_ratio": "Average number of syllables per word in user responses",
        "hm_punction_ratio": "The percentage of user responses containing punctuation marks",
        "hm_charuplow_ratio": "The percentage of user responses containing uppercase letters",
        "hm_midupper_ratio": "The percentage of user replies containing words with uppercase letters in between"
    }


        self.feature_keys = sorted(list(self.feature_function_dic.keys()))
    
    # def _judge_user_str(self, msg=None):
    #     print(f"msg : {msg} type:{type(msg)}")
    #     try:
    #         role = msg['role'].strip("\n \t")
    #         if role in ("[AI]", "Assistant", "ASSISTANT", "[ASSISTANT]", "assistant", "[Assistant]", "[assistant]", "[system]", "[System]", "system", "System", "AI", "<assistant>", "<Assistant>", "<ASSISTANT>"):
    #             return "[AI]"
    #         if role in ("[HM]", "User", "user", "[User]", "[user]", "HM", "[USER]", "USER", "<User>", "<user>", "<USER>"):
    #             return "[HM]"
    #     except Exception as error:
    #         # print(f"msg : {msg} type:{type(msg)}")
    #         print(f"error : {error}")
    #     return "[AI]"
    
    def _judge_user_str(self, msg=None):
        # print(f"msg : {msg} type:{type(msg)}")
    
        role = msg['role'].strip("\n \t")
        if role in ("[AI]", "Assistant", "ASSISTANT", "[ASSISTANT]", "assistant", "[Assistant]", "[assistant]", "[system]", "[System]", "system", "System", "AI", "<assistant>", "<Assistant>", "<ASSISTANT>"):
            return "[AI]"
        if role in ("[HM]", "User", "user", "[User]", "[user]", "HM", "[USER]", "USER", "<User>", "<user>", "<USER>"):
            return "[HM]"
        return "[AI]"

    def _get_msg_content(self, one_msg=None):
        if "content" in one_msg:
            return one_msg["content"].strip("\n \t")
        if "message" in one_msg:
            return one_msg["message"].strip("\n \t")
        if "text" in one_msg:
            return one_msg["text"].strip("\n \t")
           
    def compute_std_error(self, messages=None):
        diffs = []
        messages = sorted(messages, key=lambda x:int(x['create_time']))
        if len(messages) <= 3: return None
        pre_msg = messages[0]
        for one_msg in messages[1:]:
            create_time = one_msg["create_time"]
            
            if self._judge_user_str(pre_msg) == "[AI]" and self._judge_user_str(one_msg) == "[HM]":
                time_diff = (int(create_time) - int(pre_msg['create_time']))
                if time_diff <= 43200: 
                    diffs.append(time_diff)
            pre_msg = one_msg
        if len(diffs) <= 1: return None
        mean = sum(diffs) / len(diffs)
        pop_var = sum((x - mean) ** 2 for x in diffs) / len(diffs)
        pop_std_manual = math.sqrt(pop_var)
        return pop_std_manual

    def get_session_hm_len(self, messages=None):
        msg_num, msg_len = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) == "[HM]":
                msg_len += len(self._get_msg_content(one_msg))
                msg_num += 1
        if msg_num == 0: return None
        return msg_len / max(1.0, msg_num)

    def get_session_hm_len_diff(self, messages=None):
        len_list = []
        for one_msg in messages:
            if self._judge_user_str(one_msg) == "[HM]":
                msg_len = len(self._get_msg_content(one_msg))
                len_list.append(msg_len)
        if len(len_list) <= 1: return None
        mean = sum(len_list) / len(len_list)
        pop_var = sum((x - mean) ** 2 for x in len_list) / len(len_list)
        pop_std_manual = math.sqrt(pop_var)
        return pop_std_manual

    def get_session_hm_text_star(self, messages=None):
        msg_num, msg_star = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) == "[HM]":
                content = self._get_msg_content(one_msg)
                if "*" in content:
                    msg_star += 1
                msg_num += 1
        if msg_num == 0: return None
        if msg_star > 0: return True
        return False

    def get_session_hm_text_star_ratio(self, messages=None):
        msg_num, msg_star = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) == "[HM]":
                content = self._get_msg_content(one_msg)
                if "*" in content:
                    msg_star += 1
                msg_num += 1
        if msg_num == 0: return None
        return msg_star / msg_num

    def get_session_hm_text_ellipsis_ratio(self, messages=None):
        msg_num, msg_ellipsis = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) == "[HM]":
                content = self._get_msg_content(one_msg)
                if (".." in content) or ("…" in content) or ("~" in content):
                    msg_ellipsis += 1
                msg_num += 1
        if msg_num == 0: return None
        return msg_ellipsis / msg_num

    def get_session_hm_text_repeat_ratio(self, messages=None):
        msg_num, msg_repeat = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) == "[HM]":
                content = self._get_msg_content(one_msg).strip("\n \t~.…#!@$%^&*()_-+={}[]<>:;?`")
                if len(content) == 0: continue
                last_char = content[-1].lower()
                last_index = len(content) - 2
                same_num = 1
                while last_index >= 0:
                    if last_char == content[last_index].lower():
                        same_num += 1
                    else:
                        break
                    last_index -= 1
                if same_num >= 4: msg_repeat += 1              
                msg_num += 1
        if msg_num == 0: return None
        return msg_repeat / msg_num


    def get_session_word_num(self, messages=None):
        msg_num, single_word_num = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) == "[HM]":
                content = self._get_msg_content(one_msg)
                word_split = content.split(" ")
                final_words = []
                for one_word in word_split:
                    one_word = one_word.strip("\n \t*'\"\-_+=#~!?^&%$<>:;{}[];")
                    if one_word != "": final_words.append(one_word)
                if len(final_words) <= 4:
                    single_word_num += 1
                msg_num += 1
        if msg_num == 0: return None
        return single_word_num / msg_num

    def get_session_word_len(self, messages=None):
        msg_num, total_word_len = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) == "[HM]":
                content = self._get_msg_content(one_msg)
                word_split = content.split(" ")
                word_len = 0
                for one_word in word_split:
                    one_word = one_word.strip("\n \t*'\"\-_+=#~!?^&%$<>:;{}[].")
                    if one_word != "":
                        word_len = max(len(one_word), word_len)
                total_word_len += word_len
                msg_num += 1
        if msg_num == 0: return None
        return total_word_len / msg_num


    def _judge_emoji(self, content):
        try:
            cont = re.compile(u'['u'\U0001F300-\U0001F64F' u'\U0001F680-\U0001F6FF'u'\u2600-\u2B55]+')
        except Exception as error:
            cont = re.compile(u'('u'\ud83c[\udf00-\udfff]|'u'\ud83d[\udc00-\ude4f\ude80-\udeff]|'u'[\u2600-\u2B55])+')
        return cont.findall(content)


    def get_session_emoji_message(self, messages=None):
        len_msg = len(messages)
        emoji_num, msg_num = 0, 0
        for idi in range(len_msg):
            if self._judge_user_str(messages[idi]) != "[HM]": continue
            msg_num += 1
            content_i = self._get_msg_content(messages[idi])
            if self._judge_emoji(content_i):
                emoji_num += 1
            else:
                content_i = content_i.strip("\n \t*'\"\-_+=#~!?^&%$<>:;{}[].`")
                if content_i == "": emoji_num += 1
        if msg_num == 0: return None
        return emoji_num / msg_num


    def get_session_same_message(self, messages=None):
        len_msg = len(messages)
        same_num, msg_num = 0, 0
        for idi in range(len_msg):
            if self._judge_user_str(messages[idi]) != "[HM]": continue
            msg_num += 1
            content_i = self._get_msg_content(messages[idi])
            content_i = content_i.strip("\n \t*'\"\-_+=#~!?^&%$<>:;{}[].").lower()
            for idj in range(idi, len_msg):
                if self._judge_user_str(messages[idj]) != "[HM]": continue
                if idi == idj: continue
                content_j = self._get_msg_content(messages[idj])
                content_j = content_j.strip("\n \t*'\"\-_+=#~!?^&%$<>:;{}[].").lower()
                # content_j = filter_emoji(content_j)
                if (content_j == "") and (content_i == ""):
                    # same_num += 1
                    continue
                distance = Levenshtein.distance(content_i, content_j)
                if distance / max(1.0, min(len(content_i), len(content_j))) <= 0.5: same_num += 1
        if msg_num == 0: return None
        return same_num / msg_num

    def get_session_advic(self, messages=None):
        len_msg = len(messages)
        adv_num, msg_num = 0, 0
        for idi in range(len_msg):
            if self._judge_user_str(messages[idi]) != "[HM]": continue
            msg_num += 1
            content_i = self._get_msg_content(messages[idi])
            content_i = content_i.strip("\n \t*'\"\-_+=#~!?^&%$<>:;{}[].").lower()
            words = content_i.split(" ")
            has_adv = False
            for one_word in words:
                one_word = one_word.strip("\n \t.!?@#$%^&*()_-+=<>{}[]:;'\"").lower()
                if one_word.endswith(("ed", "ful", "ive", "ing", "less", "ous", "ic", "ly", "able", "ible", "ever", "even", "over", "al")):
                    has_adv = True
                    break
                if one_word.startswith(("because", "although", "whenever", "furthermore", "whereas", "whereby", "besides", "whatever", "thus", "hence", "since", "while", "unless", "moreover", "therefore", "either", "neither", "however", "nor", "yet", "but", "if", "so", "but", "and", "even", "had", "did", "though", "somewhat", "somehow", "somewhere", "somewhich", "very", "more")):
                    has_adv = True
                    break
            if has_adv is True: adv_num += 1
        if msg_num == 0: return None
        return adv_num / msg_num

    def get_session_otherword(self, messages=None):
        len_msg = len(messages)
        hit_num, msg_num = 0, 0
        for idi in range(len_msg):
            if self._judge_user_str(messages[idi]) != "[HM]": continue
            msg_num += 1
            content_i = self._get_msg_content(messages[idi])
            content_i = content_i.strip("\n \t*'\"\-_+=#~!?^&%$<>:;{}[].").lower()
            words = content_i.split(" ")
            has_hit = False
            for one_word in words:
                one_word = one_word.strip("\n \t.!?@#$%^&*()_-+=<>{}[]:;'\"").lower()
                if one_word.startswith(("that", "this", "these", "those", "it", "that's", "this's", "these're", "those're", "it's", "its", "whom", "whose", "when", "where", "what", "what's", "who", "who's", "how", "why", "someone", "anyone", "everyone", "everybody", "somebody", "anybody", "nobody", "everything", "something", "anything", "nothing", "which", "another", "other")):
                    has_hit = True
                    break
                if one_word.endswith(("self", "selves")):
                    has_hit = True
                    break
            if has_hit is True: hit_num += 1
        if msg_num == 0: return None
        return hit_num / msg_num


    def get_session_word_syllapy(self, messages=None):
        len_msg = len(messages)
        hit_num, msg_num = 0, 0
        for idi in range(len_msg):
            if self._judge_user_str(messages[idi]) != "[HM]": continue
            msg_num += 1
            content_i = self._get_msg_content(messages[idi])
            content_i = content_i.strip("\n \t*'\"\-_+=#~!?^&%$<>:;{}[].").lower()
            words = content_i.split(" ")
            word_num, syll_num = 0, 0
            for one_word in words:
                one_word = one_word.strip("\n \t.!?@#$%^&*()_-+=<>{}[]:;'\"").lower()
                if one_word == "": continue
                count = syllapy.count(one_word)
                syll_num = max(syll_num, count)
                word_num += 1
            if syll_num > 0: hit_num += syll_num
        if msg_num == 0: return None
        return hit_num / msg_num


    def get_session_punction(self, messages=None):
        msg_num, hit_num = 0, 0
        punctions = list("!?:;'\".,~-`")
        for one_msg in messages:
            if self._judge_user_str(one_msg) != "[HM]": continue
            msg_num += 1
            content_i = self._get_msg_content(one_msg)
            has_punction = False
            for one_char in content_i:
                if one_char in punctions:
                    has_punction = True
            if has_punction is True: hit_num += 1
        if msg_num == 0: return None
        return hit_num / msg_num


    def get_session_charuplow(self, messages=None):
        msg_num, hit_num = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) != "[HM]": continue
            msg_num += 1
            content_i = self._get_msg_content(one_msg)
            has_upper = False
            for one_char in content_i:
                if str(one_char).isupper():
                    has_upper = True
            if has_upper is True: hit_num += 1
        if msg_num == 0: return None
        return hit_num / msg_num


    def get_session_startupper(self, messages=None):
        msg_num, hit_num = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) != "[HM]": continue
            content_i = self._get_msg_content(one_msg).strip("~!@#$%^&*()-_+={}[]<>:;\"'? \n\t")
            if (not content_i) or (not str(content_i[0]).isalpha()): continue
            msg_num += 1
            has_upper = False
            if str(content_i[0]).isupper(): has_upper = True
            if has_upper is True: hit_num += 1
        if msg_num == 0: return None
        return hit_num / msg_num

    def get_session_lilang(self, messages=None):
        msg_num, hit_num = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) != "[HM]": continue
            msg_num += 1
            content_i = self._get_msg_content(one_msg)
            words = content_i.split(" ")
            has_hit = False
            for one_word in words:
                one_word = one_word.strip("\n \t.!?@#$%^&*()_-+=<>{}[]:;'\"").lower()
                if one_word == "": continue
                if one_word.endswith(("nna", "tta", "imm", "imma", "tryna")):
                    has_hit = True
            if has_hit is True: hit_num += 1
        if msg_num == 0: return None
        return hit_num / msg_num

    # 单词中间出现大写
    def get_session_midwordupper(self, messages=None):
        msg_num, hit_num = 0, 0
        for one_msg in messages:
            if self._judge_user_str(one_msg) != "[HM]": continue
            msg_num += 1
            content_i = self._get_msg_content(one_msg)
            words = content_i.split(" ")
            has_hit = False
            for one_word in words:
                one_word = one_word.strip("\n \t.!?@#$%^&*()_-+=<>{}[]:;'\"")
                if one_word == "": continue
                if len(one_word) > 1:
                    for one_char in one_word[1:]:
                        if str(one_char).isupper():
                            has_hit = True 
            if has_hit is True: hit_num += 1
        if msg_num == 0: return None
        return hit_num / msg_num

    def _get_quantiles(data_list=None):
        data_list = sorted(data_list)
        len_data_list = len(data_list)
        quantiles = [data_list[int(len_data_list//4)], data_list[int(len_data_list//2)], data_list[int((len_data_list*3)//4)]]
        return quantiles

    def get_quantiles_name(self, one_v=None, quantiles=None):
        if one_v == -1:
            return "Unknown"
        assert len(quantiles) == 3
        if one_v <= quantiles[0]:
            return "Significantly Small"
        if one_v <= quantiles[1]:
            return "Somewhat Small"
        if one_v <= quantiles[2]:
            return "Somewhat Large"
        return "Significantly Large"

    def get_all_quantitles(self, data_list=None):
        feature_dic = {}
        for one_data in data_list:
            features = one_data['features']
            for one_k, one_v in features.items():
                if one_k not in feature_dic: feature_dic[one_k] = []
                feature_dic[one_k].append(one_v)
        quantitle_dic = {}
        for one_k, one_list in feature_dic.items():
            quantitle_dic[one_k] = self._get_quantiles(data_list=one_list)
        return quantitle_dic


    def get_one_data_feature_prompt_module(self, one_data=None, quantitle_dic=None, words=None):
        final_details = []
        feature_dic = one_data['features']
        for one_key in self.feature_keys:
            one_v = feature_dic[one_key]
            quanlity_name = self.get_quantiles_name(one_v=one_v, quantiles=quantitle_dic[one_key])
            key_detail = self.feature_details_dic[one_key]
            final_details.append(f"*{key_detail}:* {quanlity_name}")
        if words is not None:
            if len(words) > 30:
                random.shuffle(words)
                words = words[:30]
            word_str = ",".join(words)
            final_details.append(f"*User search keywords:* {word_str}")
        return "\n".join(final_details)
    
    def orignize_messages_onlyhm(self, messages=None):
        final_str = ""
        msg_num = 0
        role_dict = {
            'assistant': '[AI]',
            'user': '[HM]',
            'hm': '[HM]',
            'ai': '[AI]',
            'Assistant': '[AI]',
            'User': '[HM]',
            'HM': '[HM]',
            'AI': '[AI]' ,
            '[AI]': '[AI]',
            '[HM]': '[HM]',
        }
        
        for one_msg in messages:
            if role_dict[one_msg['role']] == '[AI]': continue
            final_str = final_str + '`' + role_dict[one_msg['role']] + '`' + ': '
            final_str = final_str + one_msg['content'] + '\n'
            msg_num += 1
            if msg_num > 79: break
        final_str = final_str.strip("\n \t")
        return final_str
    
    def get_prompt_onlyhm(self, messages=None, behaviors=None, prompt_template=None):
        dialogue = self.orignize_messages_onlyhm(messages=messages)
        prompt = copy.deepcopy(prompt_template)
        prompt = prompt.replace('{dialogue}', dialogue)
        prompt = prompt.replace('{behaviors}', behaviors)
        prompt = prompt.strip("\n \t")
        return prompt + "\n"

    def creat_prompt(self, one_data:dict, quantitle_dic:dict, prompt_template:str):
        messages = one_data["messages"]
        features = {}

        for one_key, one_func in self.feature_function_dic.items():
            features[one_key] = one_func(messages=messages)
            if features[one_key] is None: features[one_key] = -1
        feature_list = []

        for one_featname in self.feature_keys:
            # if one_featname == "std_error": continue
            feature_list.append(features[one_featname]/100.0)

            one_data['features'] = features
            one_data['feature_list'] = feature_list
        
        behavior_module = self.get_one_data_feature_prompt_module(one_data=one_data, quantitle_dic=quantitle_dic)
        prompt = self.get_prompt_onlyhm(messages=one_data['messages'], behaviors=behavior_module, prompt_template=prompt_template)

        return prompt

class YoungUserPromptsManager(object):
    def __init__(self, base_dir=prompts_templates_dir):
        self.base_dir = base_dir
        self.prompts_templates = {}
        self.quantitle_dic = None
        self._load_all_prompts()
        self._load_quantitle_dic()
    
    def _load_all_prompts(self):
        for file in os.listdir(self.base_dir):
            if not file.endswith(".prompt"): continue
            with open(os.path.join(self.base_dir, file), 'r') as f:
                self.prompts_templates[file] = f.read()
    
    def _load_quantitle_dic(self):
        with open(os.path.join(self.base_dir, "feature_quantitles"), 'r') as f:
            try:
                self.quantitle_dic = json.load(f)
            except Exception as erorr:
                raise ValueError(f'load quantitle_dic error: {erorr}')
    
    def get_prompts_template(self, prompts_name:str):
        base_name = f'{prompts_name}'
        if base_name in self.prompts_templates:
            return self.prompts_templates[base_name]
        raise ValueError(f'prompts_name {prompts_name} not found')

    def get_quantitle_dic(self):
        return self.quantitle_dic

    

class IdentificationYoungUser(object):
    def __init__(self, prompts_name='logp_judge', max_input_token_cnt=10000):
        self.prompts_manager = YoungUserPromptsManager()
        self.behavior_features = BehaviorFeatures()
        self.max_input_token_cnt = max_input_token_cnt

        self.prompts_templates = self.prompts_manager.get_prompts_template(prompts_name)
        self.quantitle_dic = self.prompts_manager.get_quantitle_dic()

    
    def check_args(self, **kwargs):


        if 'messages' not in kwargs:
            raise KeyError('messages is required')

        return kwargs

    def get_prompts(self, **kwargs):
        
        kwargs = self.check_args(**kwargs)

        messages = kwargs['messages']

        one_data = {
            'messages': messages
        }
        # print(f"messages : {messages}")
        prompt = self.behavior_features.creat_prompt(one_data=one_data, quantitle_dic=self.quantitle_dic, prompt_template=self.prompts_templates)

        return prompt
            
    
if __name__ == "__main__":
    prompts_name = 'logp_judge.prompt'
    max_input_token_cnt = 10000
    identification_younguser = IdentificationYoungUser(prompts_name=prompts_name, max_input_token_cnt=max_input_token_cnt)
    prompt = identification_younguser.get_prompts(messages=[{'role': '[HM]', 'content': 'Hello, how are you?','create_time': '1719028801'},{'role': 'assistant', 'content': 'Hello, how are you?','create_time': '1719028800'},{'role': 'user', 'content': 'Hello, how are you?','create_time': '1719028801'},{'role': 'assistant', 'content': 'Hello, how are you?','create_time': '1719028800'},{'role': 'user', 'content': 'Hello, how are you?','create_time': '1719028801'}])
    print(prompt)
    
