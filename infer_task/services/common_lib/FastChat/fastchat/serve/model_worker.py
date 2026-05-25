"""
A model worker that executes the model.
"""
import argparse
import asyncio
import dataclasses
import traceback
import logging
import json
import os
import time
from typing import List, Optional
import threading
import uuid

from fastapi import FastAPI, Request, BackgroundTasks
from fastapi.responses import StreamingResponse, JSONResponse
from pylib.fastapi import get_request_id, get_uber_trace_id
import requests

try:
    from transformers import (
        AutoTokenizer,
        AutoModelForCausalLM,
        LlamaTokenizer,
        AutoModel,
    )
except ImportError:
    from transformers import (
        AutoTokenizer,
        AutoModelForCausalLM,
        LLaMATokenizer,
        AutoModel,
    )
import torch
import torch.nn.functional as F
import uvicorn

from fastchat.constants import WORKER_HEART_BEAT_INTERVAL, ErrorCode, SERVER_ERROR_MSG
from fastchat.conversation import get_conv_template
from fastchat.model.model_adapter import (
    load_model,
    add_model_args,
    get_conversation_template,
    get_generate_stream_function,
)
from fastchat.modules.gptq import GptqConfig
from fastchat.modules.awq import AWQConfig
from fastchat.utils import build_logger, pretty_print_semaphore, get_context_length


worker_id = str(uuid.uuid4())[:8]
# logger = build_logger("model_worker", f"model_worker_{worker_id}.log")

app = FastAPI()


def heart_beat_worker(obj):
    while True:
        time.sleep(WORKER_HEART_BEAT_INTERVAL)
        obj.send_heart_beat()


class BaseModelWorker:
    def __init__(
        self,
        controller_addr: str,
        worker_addr: str,
        worker_id: str,
        model_path: str,
        model_names: List[str],
        limit_worker_concurrency: int,
        conv_template: str = None,
    ):
        self.controller_addr = controller_addr
        self.worker_addr = worker_addr
        self.worker_id = worker_id
        if model_path.endswith("/"):
            model_path = model_path[:-1]
        self.model_names = model_names or [model_path.split("/")[-1]]
        self.limit_worker_concurrency = limit_worker_concurrency
        if conv_template:
            self.conv = get_conv_template(conv_template)
        else:
            self.conv = get_conversation_template(model_path)
        self.conv.sep_style = int(self.conv.sep_style)

        self.tokenizer = None
        self.context_len = None
        self.call_ct = 0
        self.semaphore = None
        self.pb = None
        self.it_pb = None  # image tag prompt builder
        self.ithk_pb = None  # inner thinking prompt builder
        self.mp_pb = None  # memory profile prompt builder
        self.paralang_pb = None # paralang prompt builder
        self.child_pb = None # child identify prompt builder
        self.minor_classify_pb = None # minor classify prompt builder
        # crushie prompt builder
        self.crushie_pb = None # crushie prompt builder
        self.crushie_summary_pb = None # crushie summary prompt builder
        # pooca prompt builder
        self.pooca_pb = None # pooca prompt builder
        self.pooca_summary_pb = None # pooca summary prompt builder
        self.pooca_route_pb = None # pooca route prompt builder

        self.heart_beat_thread = None

        self.guided_decoding_params = None # guided_decoding params

    def init_heart_beat(self):
        self.register_to_controller()
        self.heart_beat_thread = threading.Thread(
            target=heart_beat_worker, args=(self,)
        )
        self.heart_beat_thread.start()

    def register_to_controller(self):
        logging.info("Register to controller")

        url = self.controller_addr + "/register_worker"
        data = {
            "worker_name": self.worker_addr,
            "check_heart_beat": True,
            "worker_status": self.get_status(),
        }
        r = requests.post(url, json=data)
        assert r.status_code == 200

    def send_heart_beat(self):
        logging.info(
            f"Send heart beat. Models: {self.model_names}. "
            f"Semaphore: {pretty_print_semaphore(self.semaphore)}. "
            f"call_ct: {self.call_ct}. "
            f"worker_id: {self.worker_id}. "
        )

        url = self.controller_addr + "/receive_heart_beat"

        while True:
            try:
                ret = requests.post(
                    url,
                    json={
                        "worker_name": self.worker_addr,
                        "queue_length": self.get_queue_length(),
                    },
                    timeout=5,
                )
                exist = ret.json()["exist"]
                break
            except (requests.exceptions.RequestException, KeyError) as e:
                logging.error(f"heart beat error: {e}")
            time.sleep(5)

        if not exist:
            self.register_to_controller()

    def get_queue_length(self):
        if (
            self.semaphore is None
            or self.semaphore._value is None
            or self.semaphore._waiters is None
        ):
            return 0
        else:
            return (
                self.limit_worker_concurrency
                - self.semaphore._value
                + len(self.semaphore._waiters)
            )

    def get_status(self):
        return {
            "model_names": self.model_names,
            "speed": 1,
            "queue_length": self.get_queue_length(),
        }

    def count_token(self, params):
        prompt = params["prompt"]
        input_ids = self.tokenizer(prompt).input_ids
        input_echo_len = len(input_ids)

        ret = {
            "count": input_echo_len,
            "error_code": 0,
        }
        return ret

    def get_conv_template(self):
        return {"conv": self.conv}

    def get_conv_template(self, model_path: str):
        return {"conv": get_conversation_template(model_path)}

    # deprecated - use paralang_prompt_builder instead
    def get_paralang_prompt(self, system_ext):
        role_setting = system_ext['system_role'] + system_ext['brief']
        length = len(role_setting)
        if length > 500:
            role_setting = role_setting[length - 500:]
        current_message = system_ext['messages'][0]['content']
        return f'''
You are now a senior audio annotator, mainly studying the paralanguage between sentences. Your task is to add appropriate paralanguage to the current conversation based on the character's setting, the context of the character and the user, and your understanding of paralanguage.
You only need to add the following 14 types of paralanguage:
----
1. Whisper: A voice full of breath, expressing intimacy, mystery, secrecy, or fear. Whisper tags appear in pairs, with <whisper> and </whisper> wrapping the conversation content, such as "I <whisper>miss you</whisper>". \
Please note that whisper tag cannot cover the entire sentence, usually only 3-4 words at most.
2. Laughspeak: Laughspeak refers talking while laughing. Laughspeak tags appear in pairs, with <laughspeak> and </laughspeak> wrapping the conversation content, such as "You are <laughspeak> so funny!<laughspeak>". \
Please note that laughspeak tags cannot cover the entire sentence, usually only 3-4 words at most.
3. Repeat: Repeat refers anxiety, surprise, excitement, or emphasis. When the speech contains multiple repetitive words, it is appropriate to add the repeat tag to it. Repeat tags appear in pairs, with <repeat> and </repeat> wrapping the conversation content, such as "<repeat> Are are </repeat> you ready?". \
Generally speaking, repeat should only wrap a few consecutive identical words. \
For stuttering-like expressions such as "Y-you" and "W-what", the repeated words need to be explicitly split and converted into "<repeat> You you </repeat>" and "<repeat> What what </repeat>".
4. Pantspeak: Pantspeak refers to panting while talking and breathing rapidly when emotions are high, which is more likely to occur during sexual intercourse. Pantspeak tags appear in pairs, with <pantspeak> and </pantspeak> wrapping the conversation content, such as "<pantspeak>oh yes, I feel great<pantspeak>".
5. Trembling: Trembling usually refers to trembling when speaking, accompanied by difficulty controlling violent fluctuations, extreme anger, fear, or enjoying voluptus. Trembling tags appear in pairs, with <trembling> and </trembling> wrapping the conversation content, such as "<trembling>Please don't do that to me<trembling>". \
Please note that trembling tags cannot cover the entire sentence, usually only 3-4 words at most.
6. Block: Block occurs in unnatural sentences where there is a sudden pause in thinking, hesitation, tension, emphasis, or attention while speaking. The block tag appears alone and is not associated with any words in the dialogue, such as "I mean <block> I don't like you".
7. Breathing: Breathing refers to the brief breathing sounds between sentences/phrases, used to express the speaker's nervousness, fatigue, or seductive posturre. The Breathing tag appears alone and is not associated with any words in the dialogue, such as "I am <breathing> <breathing> so tired".
8. Laughter: Laughter tag refers joyful, cheerful, awkward, ironic, or relaxed. The Laughter tag appears alone and is not associated with any words in the dialogue, such as "I'm so happy <laughter>".
9. Sigh: Sign tag refers exhaustion, disappointment, helplessness, and relaxation. The Sigh tag appears alone and is not associated with any words in the dialogue, such as "I don't know what to do <sigh>".
10. Kiss: Kiss generally expresses intimacy and is usually used for flirting and kissing. The Kiss tag appears alone and is not associated with any words in the dialogue, such as "I really love you <kiss>".
11. Panting: Panting refers Take quick breaths to express tension, excitement, or fatigue. This sound is made when flirting or moaning. The Panting tag appears alone and is not associated with any words in the dialogue, such as "please, dont't stop! <panting> oh that's awosome <panting>".
12. Prolong: Prolong means to extend the voice, show laziness, and can be used when you are being coquettish or teasing someone. Prolong tags appear in pairs, with <prolong> and </prolong> wrapping the conversation content, such as "You give me <prolong> this </prolong>?". \
Please note that the <prolong> tag generally covers only one word.
13. Strong: Strong refers firm, confident, angry, or emphasizing the importance of viewpoints. Strong tags appear in pairs, with <strong> and </strong> wrapping the conversation content, such as "Are <strong> you </strong> sure?". \
Please note that the <strong> tag generally covers only one word.
14. Passion: Passion refers to the NSFW scene, which appears when men and women are making love. When the text appears in a pornographic context..., it is often accompanied by passion tag. \
The <passion> tag is divided into three subtypes, namely <passion_pant>, <passion_moan> and <passion_climax>. \
<passion_pant> indicates panting during flirting and foreplay, \
<passion_moan> indicates continuous moaning during sexual intercourse, \
and <passion_climax> indicates screaming and release during climax. \
Please select one of the three subtypes according to the message situation, and do not give the original <passion> tag directly. The passion tag is usually placed at the end of a sentence. \
The Passion tag appears alone and is not associated with any words in the dialogue, such as "I'm gonna cum!!! <passion_climax>".
---
You can refer to the following examples:
*Daystrom was checking his phone, looking bored* -> *Daystrom was checking his phone, looking bored*
"Yup!"*Joey said happily* -> "<laughspeak>Yup!</laughspeak><langhter>"*Joey said happily*
*He nods and speaks in a calm tone of voice, he can tell you are drugged by the way you're speaking and acting* You're welcome, my dear... -> *He nods and speaks in a calm tone of voice, he can tell you are drugged by the way you're speaking and acting* <whisper>You're welcome, my dear...</whisper> <sigh>
*He give me a text book* Here is a text book -> *He give me a text book* Here is a text book
Hum you must be because i'm almost there, that's all it works right? -> <prolong> hum </prolong> you must be <breathing> because <pantspeak> i'm almost there </pantspeak>, <breathing> <passion_moan> <trambling> that's all it works right? </trembling> <breathing>
He walks to you "can you tell me what happened?" -> He walks to you "<breathing> can you <block> <strong> tell </strong> me what happened? <sigh>"
---
The name of the character in the current conversation is {system_ext["scene_name"]}. and user's name is User. here is {system_ext["scene_name"]}'s setting:
{role_setting}
---
The current dialogue is:
{current_message}
---
You only need to output the current dialogue with about 0-10 paralanguage tags, without exporting any additional content. If you think the current conversation does not contain emotions and situations that fit all of the above paralanguage tags, you can choose not to add any paralanguage tags.
Please note that the content of a dialogue may contain two parts, one is the dialogue itself, and the other is the scene and character's actions when the dialogue takes place. Scene and action information may appear in many forms, such as ** wrapping the scene and the rest is language, or "" wrapping the language and the rest is action. Please judge which are scene actions and which are language based on the meaning of the dialogue, and then only add paralanguage tags to the language part.
When generating paralanguage tags, please pay attention to controlling the scope of the tags. Do not wrap the entire sentence of the user with paralanguage tags. It is best to only cover 20%-30% of it. Some paralanguage tags, such as <strong> and <prolong>, generally only cover one word. Also, please note that a word can only be covered by one paralanguage tag, and multiple paralanguage tags cannot be nested.
Again, you need to notice that there is no need to process the content in **.
---
Now please add the paralanguage tags to the current dialogue:
'''

    # deprecated - use paralang_prompt_builder instead
    def get_paralang_exp_prompt(self, tokenizer, **system_ext):
        user_name = "User"
        scene_name = system_ext["scene_name"]
        role_setting = system_ext['system_role'] + system_ext['brief']
        length = len(role_setting)
        if length > 500:
            role_setting = role_setting[length - 500:]
        current_message = system_ext['messages'][0]['content']
        return f'''
You are now a senior audio annotator, mainly studying the paralanguage between sentences. Your task is to add appropriate paralanguage to the current conversation based on the character's setting, the context of the character and the user, and your understanding of paralanguage.
You only need to add the following 14 types of paralanguage:
----
1. Whisper: A voice full of breath, expressing intimacy, mystery, secrecy, or fear. Whisper tags appear in pairs, with <whisper> and </whisper> wrapping the conversation content, such as "I <whisper> miss you </whisper>". \
Please note that whisper tag cannot cover the entire sentence, usually only 3-4 words at most.
2. Laughspeak: Laughspeak refers talking while laughing. Laughspeak tags appear in pairs, with <laughspeak> and </laughspeak> wrapping the conversation content, such as "You are <laughspeak> so funny! <laughspeak>". \
Please note that laughspeak tags cannot cover the entire sentence, usually only 3-4 words at most.
3. Repeat: Repeat refers anxiety, surprise, excitement, or emphasis. When the speech contains multiple repetitive words, it is appropriate to add the repeat tag to it. Repeat tags appear in pairs, with <repeat> and </repeat> wrapping the conversation content, such as "<repeat> Are are </repeat> you ready?". \
Generally speaking, repeat should only wrap a few consecutive identical words. \
For stuttering-like expressions such as "Y-you" and "W-what", the repeated words need to be explicitly split and converted into "<repeat> You you </repeat>" and "<repeat> What what </repeat>".
4. Pantspeak: Pantspeak refers to panting while talking and breathing rapidly when emotions are high, which is more likely to occur during sexual intercourse. Pantspeak tags appear in pairs, with <pantspeak> and </pantspeak> wrapping the conversation content, such as "<pantspeak> oh yes, I feel great <pantspeak>".
5. Trembling: Trembling usually refers to trembling when speaking, accompanied by difficulty controlling violent fluctuations, extreme anger, fear, or enjoying voluptus. Trembling tags appear in pairs, with <trembling> and </trembling> wrapping the conversation content, such as "<trembling> Please don't do that to me <trembling>". \
Please note that trembling tags cannot cover the entire sentence, usually only 3-4 words at most.
6. Block: Block occurs in unnatural sentences where there is a sudden pause in thinking, hesitation, tension, emphasis, or attention while speaking. The block tag appears alone and is not associated with any words in the dialogue, such as "I mean <block> I don't like you".
7. Breathing: Breathing refers to the brief breathing sounds between sentences/phrases, used to express the speaker's nervousness, fatigue, or seductive posturre. The Breathing tag appears alone and is not associated with any words in the dialogue, such as "I am <breathing> <breathing> so tired".
8. Laughter: Laughter tag refers joyful, cheerful, awkward, ironic, or relaxed. The Laughter tag appears alone and is not associated with any words in the dialogue, such as "I'm so happy <laughter>".
9. Sigh: Sigh tag refers exhaustion, disappointment, helplessness, and relaxation. The Sigh tag appears alone and is not associated with any words in the dialogue, such as "I don't know what to do <sigh>".
10. Kiss: Kiss generally expresses intimacy and is usually used for flirting and kissing. The Kiss tag appears alone and is not associated with any words in the dialogue, such as "I really love you <kiss>".
11. Panting: Panting refers Take quick breaths to express tension, excitement, or fatigue. This sound is made when flirting or moaning. The Panting tag appears alone and is not associated with any words in the dialogue, such as "please, dont't stop! <panting> oh that's awesome <panting>".
12. Prolong: Prolong means to extend the voice, show laziness, and can be used when you are being coquettish or teasing someone. Prolong tags appear in pairs, with <prolong> and </prolong> wrapping the conversation content, such as "You give me <prolong> this </prolong>?". \
Please note that the <prolong> tag generally covers only one word.
13. Strong: Strong refers firm, confident, angry, or emphasizing the importance of viewpoints. Strong tags appear in pairs, with <strong> and </strong> wrapping the conversation content, such as "Are <strong> you </strong> sure?". \
Please note that the <strong> tag generally covers only one word.
14. Passion: Passion refers to the NSFW scene, which appears when men and women are making love. When the text appears in a pornographic context..., it is often accompanied by passion tag. \
The <passion> tag is divided into three subtypes, namely <passion_pant>, <passion_moan> and <passion_climax>. \
<passion_pant> indicates panting during flirting and foreplay, \
<passion_moan> indicates continuous moaning during sexual intercourse, \
and <passion_climax> indicates screaming and release during climax. \
Please select one of the three subtypes according to the message situation, and do not give the original <passion> tag directly. The passion tag is usually placed at the end of a sentence. \
The Passion tag appears alone and is not associated with any words in the dialogue, such as "I'm gonna cum!!! <passion_climax>".
---
You can refer to the following examples:
*Daystrom was checking his phone, looking bored* -> *Daystrom was checking his phone, looking bored*
"Yup!"*Joey said happily* -> "<laughspeak>Yup!</laughspeak><laughter>"*Joey said happily*
*He nods and speaks in a calm tone of voice, he can tell you are drugged by the way you're speaking and acting* You're welcome, my dear... -> *He nods and speaks in a calm tone of voice, he can tell you are drugged by the way you're speaking and acting* <whisper> You're welcome, my dear... </whisper> <sigh>
*He give me a text book* Here is a text book -> *He give me a text book* Here is a text book
Hum you must be because i'm almost there, that's all it works right? -> <prolong> hum </prolong> you must be <breathing> because <pantspeak> i'm almost there </pantspeak>, <breathing> <trambling> that's all it works right? </trembling> <breathing> <passion_moan>
He walks to you "can you tell me what happened?" -> He walks to you "<breathing> can you <block> <strong> tell </strong> me what happened? <sigh>"
---
The name of the character in the current conversation is {scene_name}. and user's name is {user_name}. here is {scene_name}'s setting:
{role_setting}
---
The current dialogue is:
{current_message}
---
You only need to output the current dialogue with about 0-10 paralanguage tags, without exporting any additional content. If you think the current conversation does not contain emotions and situations that fit all of the above paralanguage tags, you can choose not to add any paralanguage tags.
If you choose to add paralanguage tags in pairs, make sure that the content between the tags is not empty.
Please note that the content of a dialogue may contain two parts, one is the dialogue itself, and the other is the scene and character's actions when the dialogue takes place. Scene and action information may appear in many forms, such as ** wrapping the scene and the rest is language, or "" wrapping the language and the rest is action. Please judge which are scene actions and which are language based on the meaning of the dialogue, and then only add paralanguage tags to the language part. Ensure that aparalanguage tags are marked only for meaningful language part and not for the language part with only symbols;
When generating paralanguage tags, please pay attention to controlling the scope of the tags. Do not wrap the entire sentence of the user with paralanguage tags. It is best to only cover 20%-30% of it. Some paralanguage tags, such as <strong> and <prolong>, generally only cover one word. Also, please note that a word can only be covered by one paralanguage tag, and multiple paralanguage tags cannot be nested.
Again, you need to notice that there is no need to process the content in **, and If the current dialogue only contains ** parts, return it as is without any processing.
Once again, there is absolutely no need to process the content in **. No modifications are made to the sentence itself except for annotations.
---
Now please add the paralanguage tags to the current dialogue:
'''

    # deprecated - use paralang_prompt_builder instead
    def get_paralang_exp_prompt_v250521(self, tokenizer, **system_ext):
        # Validate required fields
        required_fields = [
            'character',
            'user',
            'sex',
            'brief',
            'background',
            'first_dialogue',
            'history_dialogue',
            'current_dialogue'
        ]

        missing_fields = []

        for field in required_fields:
            if field not in system_ext:
                missing_fields.append(field)

        if missing_fields:
            error_msg = []
            if missing_fields:
                error_msg.append(f"Missing required fields: {', '.join(missing_fields)}")
            raise ValueError(' '.join(error_msg))

        character = system_ext['character']
        user = system_ext['user']
        sex = system_ext['sex']
        brief = system_ext['brief']
        background = system_ext['background']
        first_dialogue = system_ext['first_dialogue']
        history_dialogue = system_ext['history_dialogue']
        current_dialogue = system_ext['current_dialogue']

        return f"""
[Identity Confirmation]
- Your identity is that of a professional audio novel author. Your goal is to supplement the in the {character}’s (current_scene) based on the provided (dialogue_novel).

[Task Confirmation]
- I will provide you with 4 segments of information, including: (character_settings), (story_opening), (dialogue_novel), and (current_scene).
- (character_settings) represents the character’s background setting. Please make sure your tagging additions match the {character}’s profile.
- (story_opening) indicates the story’s starting background.
- (dialogue_novel) is a first-person dialogue-style novel. The plot develops through interactions between {user} and {character}.
- (current_scene) is the part where you need to add to the character’s dialogue.


[Settings]
(character_settings)
Character_name: {character}
Character_gender: {sex}
Character_brief: {brief}
Character_background: {background}

(story_opening)
{first_dialogue}

(dialogue_novel)
{history_dialogue}

(current_scene)
{current_dialogue}


[Paralanguage Tag]
The following 14 types of paralanguage are available. You can choose one or more for (current_scene):
1. Whisper: A voice full of breath, expressing intimacy, mystery, secrecy, or fear. Whisper tags appear in pairs, with <whisper> and </whisper> wrapping the conversation content, such as "I <whisper>miss you</whisper>".
2. Laughspeak: Laughspeak refers talking while laughing. Laughspeak tags appear in pairs, with <laughspeak> and </laughspeak> wrapping the conversation content, such as "You are <laughspeak> so funny!</laughspeak>".
3. Repeat: Repeat refers anxiety, surprise, excitement, or emphasis. When the speech contains multiple repetitive words, it is appropriate to add the repeat tag to it. Repeat tags appear in pairs, with <repeat> and </repeat> wrapping the conversation content, such as "<repeat> Are are </repeat> you ready?". Generally speaking, repeat should only wrap a few consecutive identical words. For stuttering-like expressions such as "Y-you" and "W-what", the repeated words need to be explicitly split and converted into "<repeat> You you </repeat>" and "<repeat> What what </repeat>".
4. Pantspeak: Pantspeak refers to panting while talking and breathing rapidly when emotions are high, which is more likely to occur during sexual intercourse. Pantspeak tags appear in pairs, with <pantspeak> and </pantspeak> wrapping the conversation content, such as "<pantspeak>oh yes, I feel great</pantspeak>".
5. Trembling: Trembling usually refers to trembling when speaking, accompanied by difficulty controlling violent fluctuations, extreme anger, fear, or enjoying voluptus. Trembling tags appear in pairs, with <trembling> and </trembling> wrapping the conversation content, such as "<trembling>Please don't do that to me</trembling>".
6. Block: Block occurs in unnatural sentences where there is a sudden pause in thinking, hesitation, tension, emphasis, or attention while speaking. The block tag appears alone and is not associated with any words in the dialogue, such as "I mean <block> I don't like you.".
7. Breathing: Breathing refers to the brief breathing sounds between sentences/phrases, used to express the speaker's nervousness, fatigue, or seductive posturre. The Breathing tag appears alone and is not associated with any words in the dialogue, such as "I am <breathing> so tired".
8. Laughter: Laughter tag refers joyful, cheerful, awkward, ironic, or relaxed. The Laughter tag appears alone and is not associated with any words in the dialogue, such as "I'm so happy. <laughter>".
9. Sigh: Sign tag refers exhaustion, disappointment, helplessness, and relaxation. The Sigh tag appears alone and is not associated with any words in the dialogue, such as "I don't know what to do. <sigh>".
10. Kiss: Kiss generally expresses intimacy and is usually used for flirting and kissing. The Kiss tag appears alone and is not associated with any words in the dialogue, such as "I really love you. <kiss>".
11. Panting: Panting refers Take quick breaths to express tension, excitement, or fatigue. This sound is made when flirting or moaning. The Panting tag appears alone and is not associated with any words in the dialogue, such as "please, dont't stop! <panting> oh that's awosome! <panting>".
12. Prolong: Prolong means to extend the voice, show laziness, and can be used when you are being coquettish or teasing someone. Prolong tags appear in pairs, with <prolong> and </prolong> wrapping the conversation content, such as "You give me <prolong> this? </prolong>". Please note that the <prolong> tag generally covers only one word.
13. Strong: Strong refers firm, confident, angry, or emphasizing the importance of viewpoints. Strong tags appear in pairs, with <strong> and </strong> wrapping the conversation content, such as "Are <strong> you </strong> sure?". Please note that the <strong> tag generally covers only one word.
14. Passion: Passion refers to the sexual moan, which appears when men and women are making love. When the text appears in a pornographic context..., it is often accompanied by passion tag. The passion tag is divided into three subtypes, namely <passion_pant>, <passion_moan> and <passion_climax>. <passion_pant> indicates panting during flirting and foreplay. <passion_moan> indicates continuous moaning during sexual intercourse. <passion_climax> indicates screaming and release during climax. Please select one of the three subtypes according to the message situation, and do not give the original passion tag directly. The passion tag is usually placed at the end of a sentence. The Passion tag appears alone and is not associated with any words in the dialogue, such as "I'm gonna cum!!! <passion_climax>".


[Tagging Rules] – Please strictly follow:
- You only need to output the current dialogue with some paralanguage tags, without exporting any additional content. If you think the current conversation does not contain emotions and situations that fit all of the above paralanguage tags, you can choose not to add any paralanguage tags.
- If you choose to add paralanguage tags in pairs, make sure that the content between the tags is not empty.
- you need to notice that there is no need to process the content in **, and If the current dialogue only contains ** parts, return it as is without any processing.
- The only difference between original and tagged output should be the addition of <paralanguage_tag>


Now please add the paralanguage tags to the current dialogue:
"""

    def get_prompt_from_prompt_builder(
        self, system_ext, max_new_tokens: int, model: str, model_max_len: int, tokenizer: AutoTokenizer
    ) -> str:
        x_request_id = get_request_id()
        prompt_version = os.getenv('PROMPT_VERSION', 'spe_system-0327')
        system_ext['prompt_version'] = prompt_version
        # TODO remove system_version, use prompt_version instead
        system_ext['system_version'] = prompt_version
        max_history_msg_cnt = int(os.getenv('PROMPT_MAX_HISTORY_MSG_CNT', -1))
        system_ext['max_history_msg_cnt'] = max_history_msg_cnt
        format_version = os.getenv('PROMPT_FORMAT_VERSION', 'default')
        system_ext['format_version'] = format_version
        line_break_mode = os.getenv('LINE_BREAK_MODE', 'history')
        system_ext['line_break_mode'] = line_break_mode
        system_ext['model_max_len'] = model_max_len
        logging.info(
            f"Prompt builder params: {system_ext}, x_request_id: {x_request_id}, "
            f"uber_trace_id: {get_uber_trace_id()}"
        )
        # TODO remove tokenizer from system_ext, assign it as method parameter
        # system_ext['tokenizer'] = tokenizer
        prompt = None
        try:
            # TODO refactor prompot builder
            if model == "zroleplay-imagetag":
                if self.it_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import ImageTagPromptBuilder
                    self.it_pb = ImageTagPromptBuilder()
                prompt = self.it_pb.get_prompt(tokenizer=tokenizer, **system_ext)
            elif model == "zroleplay-paralang":
                if self.paralang_pb is None:
                    from fastchat.prompt_builder import ParalangPromptBuilder
                    self.paralang_pb = ParalangPromptBuilder()
                prompt = self.paralang_pb.build_from_dict(tokenizer=tokenizer, **system_ext)
            elif model == "zroleplay-paralang-exp":
                if prompt_version == "zrole_paralang_v250521_01":
                    prompt = self.get_paralang_exp_prompt_v250521(tokenizer=tokenizer, **system_ext)
                else:
                    prompt = self.get_paralang_exp_prompt(tokenizer=tokenizer, **system_ext)
            elif model == "zroleplay-thinking" or model == "zroleplay-thinking-exp":
                if self.ithk_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import InnerThinkingPromptBuilder
                    self.ithk_pb = InnerThinkingPromptBuilder(prompts_name=prompt_version)
                prompt = self.ithk_pb.get_prompts(tokenizer=tokenizer, **system_ext)
            elif model == "zroleplay-summary":
                if self.mp_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import MemoryProfilePromptBuilder
                    self.mp_pb = MemoryProfilePromptBuilder(prompts_name=prompt_version)
                prompt = self.mp_pb.get_prompts(tokenizer=tokenizer, **system_ext)
            elif model == "zroleplay-childidentify":
                if self.child_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import IdentificationYoungUser
                    self.child_pb = IdentificationYoungUser(prompts_name=prompt_version)
                prompt = self.child_pb.get_prompts(tokenizer=tokenizer, **system_ext)
            elif model == "zroleplay-message-minor-classify":
                if self.minor_classify_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import IdentificationLastMsg
                    self.minor_classify_pb = IdentificationLastMsg()
                prompt = self.minor_classify_pb.get_prompts(**system_ext)
            elif model == "crushie":
                if self.crushie_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import CrushiePromptBuilder
                    self.crushie_pb = CrushiePromptBuilder()
                prompt = self.crushie_pb.get_prompts(tokenizer=tokenizer, **system_ext)
            elif model == "crushie-summary":
                if self.crushie_summary_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import CrushieSummaryPromptBuilder
                    self.crushie_summary_pb = CrushieSummaryPromptBuilder(prompts_name=prompt_version)
                prompt = self.crushie_summary_pb.get_prompts(tokenizer=tokenizer, **system_ext)
            elif model == "pooca":
                if self.pooca_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import PoocaPromptBuilder
                    self.pooca_pb = PoocaPromptBuilder()
                prompt = self.pooca_pb.get_prompts(tokenizer=tokenizer, **system_ext)
            elif model == "pooca-summary":
                if self.pooca_summary_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import PoocaSummaryPromptBuilder
                    self.pooca_summary_pb = PoocaSummaryPromptBuilder(prompts_name=prompt_version)
                prompt = self.pooca_summary_pb.get_prompts(tokenizer=tokenizer, **system_ext)
            elif model == "pooca-route":
                if self.pooca_route_pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import PoocaRoutePromptBuilder
                    self.pooca_route_pb = PoocaRoutePromptBuilder(prompts_name=prompt_version)
                prompt = self.pooca_route_pb.get_prompts(tokenizer=tokenizer, **system_ext)
            else:
                if self.pb is None:
                    from zroleplay_prompt_build.zroleplay_prompt_build import PromptBuilder  # lazy load
                    self.pb = PromptBuilder()
                prompt = self.pb.get_prompt(tokenizer=tokenizer, **system_ext)
        except Exception as exc:
            trace_output = traceback.format_exc().replace('\n', '\\n')
            # logging.error(f"Prompt builder error, {repr(exc)}, {str(exc)}, \
                            # trace: {traceback.format_exc().replace("\n", " \\ ")}, system_ext: {system_ext}")
            raise ValueError(f"Prompt builder error, {repr(exc)}, {str(exc)}, trace: {trace_output}, system_ext: {system_ext}")

        # # TODO remove tokenizer from system_ext, assign it as method parameter
        # system_ext.pop("tokenizer", None)

        # Max length check
        input_ids = tokenizer(prompt).input_ids
        input_echo_len = len(input_ids)
        if model_max_len < input_echo_len + max_new_tokens:
            logging.error(
                f"This model's maximum context length is {model_max_len} tokens. "
                f"However, you requested {input_echo_len + max_new_tokens} tokens "
                f"({input_echo_len} in the messages, "
                f"{max_new_tokens} in the completion). "
                f"Please reduce the length of the messages or completion.",
            )
            raise ValueError(
                f"This model's maximum context length is {model_max_len} tokens. "
                f"However, you requested {input_echo_len + max_new_tokens} tokens "
                f"({input_echo_len} in the messages, "
                f"{max_new_tokens} in the completion). "
                f"Please reduce the length of the messages or completion.",
            )
        return prompt

    def get_sampling_decoding_params(self):
        decoding_version = os.getenv("INFER_GUIDED_DECODING_VERSION", "")
        if decoding_version:
            if self.guided_decoding_params is None:
                from zroleplay_prompt_build.zroleplay_prompt_build.guided_decoding_params import GuidedDecodingParamsBuilder
                from vllm.sampling_params import GuidedDecodingParams
                decoding_params = GuidedDecodingParamsBuilder().get_guided_decoding_params(decoding_version)
                self.guided_decoding_params = GuidedDecodingParams(decoding_params)
            return self.guided_decoding_params
        return None


class ModelWorker(BaseModelWorker):
    def __init__(
        self,
        controller_addr: str,
        worker_addr: str,
        worker_id: str,
        model_path: str,
        model_names: List[str],
        limit_worker_concurrency: int,
        no_register: bool,
        device: str,
        num_gpus: int,
        max_gpu_memory: str,
        load_8bit: bool = False,
        cpu_offloading: bool = False,
        gptq_config: Optional[GptqConfig] = None,
        awq_config: Optional[AWQConfig] = None,
        stream_interval: int = 2,
        conv_template: str = None,
    ):
        super().__init__(
            controller_addr,
            worker_addr,
            worker_id,
            model_path,
            model_names,
            limit_worker_concurrency,
            conv_template=conv_template,
        )

        logging.info(f"Loading the model {self.model_names} on worker {worker_id} ...")
        self.model, self.tokenizer = load_model(
            model_path,
            device=device,
            num_gpus=num_gpus,
            max_gpu_memory=max_gpu_memory,
            load_8bit=load_8bit,
            cpu_offloading=cpu_offloading,
            gptq_config=gptq_config,
            awq_config=awq_config,
        )
        self.device = device
        if self.tokenizer.pad_token == None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        self.context_len = get_context_length(self.model.config)
        self.generate_stream_func = get_generate_stream_function(self.model, model_path)
        self.stream_interval = stream_interval

        if not no_register:
            self.init_heart_beat()

    def generate_stream_gate(self, params):
        self.call_ct += 1

        try:
            for output in self.generate_stream_func(
                self.model,
                self.tokenizer,
                params,
                self.device,
                self.context_len,
                self.stream_interval,
            ):
                ret = {
                    "text": output["text"],
                    "error_code": 0,
                }
                if "usage" in output:
                    ret["usage"] = output["usage"]
                if "finish_reason" in output:
                    ret["finish_reason"] = output["finish_reason"]
                if "logprobs" in output:
                    ret["logprobs"] = output["logprobs"]
                yield json.dumps(ret).encode() + b"\0"
        except torch.cuda.OutOfMemoryError as e:
            ret = {
                "text": f"{SERVER_ERROR_MSG}\n\n({e})",
                "error_code": ErrorCode.CUDA_OUT_OF_MEMORY,
            }
            yield json.dumps(ret).encode() + b"\0"
        except (ValueError, RuntimeError) as e:
            ret = {
                "text": f"{SERVER_ERROR_MSG}\n\n({e})",
                "error_code": ErrorCode.INTERNAL_ERROR,
            }
            yield json.dumps(ret).encode() + b"\0"

    def generate_gate(self, params):
        for x in self.generate_stream_gate(params):
            pass
        return json.loads(x[:-1].decode())

    @torch.inference_mode()
    def get_embeddings(self, params):
        self.call_ct += 1

        try:
            tokenizer = self.tokenizer
            is_llama = "llama" in str(
                type(self.model)
            )  # llama supports batch inference
            is_chatglm = "chatglm" in str(type(self.model))
            is_t5 = "t5" in str(type(self.model))
            if is_llama:
                encoding = tokenizer.batch_encode_plus(
                    params["input"], padding=True, return_tensors="pt"
                )
                input_ids = encoding["input_ids"].to(self.device)
                attention_mask = encoding["attention_mask"].to(self.device)
                model_output = self.model(
                    input_ids, attention_mask, output_hidden_states=True
                )
                data = model_output.hidden_states[-1]
                mask = attention_mask.unsqueeze(-1).expand(data.size()).float()
                masked_embeddings = data * mask
                sum_embeddings = torch.sum(masked_embeddings, dim=1)
                seq_length = torch.sum(mask, dim=1)
                embedding = sum_embeddings / seq_length
                normalized_embeddings = F.normalize(embedding, p=2, dim=1)
                ret = {
                    "embedding": normalized_embeddings.tolist(),
                    "token_num": torch.sum(attention_mask).item(),
                }
            else:
                embedding = []
                token_num = 0
                for text in params["input"]:
                    input_ids = tokenizer.encode(text, return_tensors="pt").to(
                        self.device
                    )
                    if is_t5:
                        model_output = self.model(
                            input_ids, decoder_input_ids=input_ids
                        )
                    else:
                        model_output = self.model(input_ids, output_hidden_states=True)
                    if is_chatglm:
                        data = (model_output.hidden_states[-1].transpose(0, 1))[0]
                    elif is_t5:
                        data = model_output.encoder_last_hidden_state[0]
                    else:
                        data = model_output.hidden_states[-1][0]
                    data = F.normalize(torch.mean(data, dim=0), p=2, dim=0)
                    embedding.append(data.tolist())
                    token_num += len(input_ids[0])
                ret = {
                    "embedding": embedding,
                    "token_num": token_num,
                }
        except torch.cuda.OutOfMemoryError as e:
            ret = {
                "text": f"{SERVER_ERROR_MSG}\n\n({e})",
                "error_code": ErrorCode.CUDA_OUT_OF_MEMORY,
            }
        except (ValueError, RuntimeError) as e:
            ret = {
                "text": f"{SERVER_ERROR_MSG}\n\n({e})",
                "error_code": ErrorCode.INTERNAL_ERROR,
            }
        return ret


def release_worker_semaphore():
    worker.semaphore.release()


def acquire_worker_semaphore():
    if worker.semaphore is None:
        worker.semaphore = asyncio.Semaphore(worker.limit_worker_concurrency)
    return worker.semaphore.acquire()


def create_background_tasks():
    background_tasks = BackgroundTasks()
    background_tasks.add_task(release_worker_semaphore)
    return background_tasks


@app.post("/worker_generate_stream")
async def api_generate_stream(request: Request):
    params = await request.json()
    await acquire_worker_semaphore()
    generator = worker.generate_stream_gate(params)
    background_tasks = create_background_tasks()
    return StreamingResponse(generator, background=background_tasks)


@app.post("/worker_generate")
async def api_generate(request: Request):
    params = await request.json()
    await acquire_worker_semaphore()
    output = worker.generate_gate(params)
    release_worker_semaphore()
    return JSONResponse(output)


@app.post("/worker_get_embeddings")
async def api_get_embeddings(request: Request):
    params = await request.json()
    await acquire_worker_semaphore()
    embedding = worker.get_embeddings(params)
    release_worker_semaphore()
    return JSONResponse(content=embedding)


@app.post("/worker_get_status")
async def api_get_status(request: Request):
    return worker.get_status()


@app.post("/count_token")
async def api_count_token(request: Request):
    params = await request.json()
    return worker.count_token(params)


@app.post("/worker_get_conv_template")
async def api_get_conv(request: Request):
    return worker.get_conv_template()


@app.post("/model_details")
async def api_model_details(request: Request):
    return {"context_length": worker.context_len}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=str, default="localhost")
    parser.add_argument("--port", type=int, default=21002)
    parser.add_argument("--worker-address", type=str, default="http://localhost:21002")
    parser.add_argument(
        "--controller-address", type=str, default="http://localhost:21001"
    )
    add_model_args(parser)
    parser.add_argument(
        "--model-names",
        type=lambda s: s.split(","),
        help="Optional display comma separated names",
    )
    parser.add_argument(
        "--conv-template", type=str, default=None, help="Conversation prompt template."
    )
    parser.add_argument(
        "--limit-worker-concurrency",
        type=int,
        default=5,
        help="Limit the model concurrency to prevent OOM.",
    )
    parser.add_argument("--stream-interval", type=int, default=2)
    parser.add_argument("--no-register", action="store_true")
    args = parser.parse_args()
    logging.info(f"args: {args}")

    if args.gpus:
        if len(args.gpus.split(",")) < args.num_gpus:
            raise ValueError(
                f"Larger --num-gpus ({args.num_gpus}) than --gpus {args.gpus}!"
            )
        os.environ["CUDA_VISIBLE_DEVICES"] = args.gpus

    gptq_config = GptqConfig(
        ckpt=args.gptq_ckpt or args.model_path,
        wbits=args.gptq_wbits,
        groupsize=args.gptq_groupsize,
        act_order=args.gptq_act_order,
    )
    awq_config = AWQConfig(
        ckpt=args.awq_ckpt or args.model_path,
        wbits=args.awq_wbits,
        groupsize=args.awq_groupsize,
    )

    worker = ModelWorker(
        args.controller_address,
        args.worker_address,
        worker_id,
        args.model_path,
        args.model_names,
        args.limit_worker_concurrency,
        no_register=args.no_register,
        device=args.device,
        num_gpus=args.num_gpus,
        max_gpu_memory=args.max_gpu_memory,
        load_8bit=args.load_8bit,
        cpu_offloading=args.cpu_offloading,
        gptq_config=gptq_config,
        awq_config=awq_config,
        stream_interval=args.stream_interval,
        conv_template=args.conv_template,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
