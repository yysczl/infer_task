from audioop import add
import json
import os
import re

from .build_prompt import PromptBuilder

base_dir = os.path.dirname(__file__)
prompts_templates_dir = os.path.join(base_dir, 'data', 'pooca_prompts_templates')

class PoocaSummaryPromptsManager(object):

    def __init__(self, base_dir=prompts_templates_dir):
        self.base_dir = base_dir
        self.prompts_templates = {}
        self._load_all_prompts()
    
    def _load_all_prompts(self):
        for file in os.listdir(self.base_dir):
            with open(os.path.join(self.base_dir, file), 'r') as f:
                self.prompts_templates[file] = f.read()
    
    def get_prompts_template(self, prompt_name:str, msg_type:int=1):
        base_name = f'{prompt_name}.prompt'
        if msg_type == 2:
            base_name = 'voice_' + base_name
        if base_name in self.prompts_templates:
            return self.prompts_templates[base_name]
        raise ValueError(f'prompt_name {prompt_name} not found')


class PoocaSummaryPromptBuilder(object):
    def __init__(self, prompts_name='0512_v1_online', max_input_token_cnt=3500):
        self.base_pb = PromptBuilder()
        self.prompts_name = prompts_name
        self.prompts_manager = PoocaSummaryPromptsManager()
        self.max_input_token_cnt = max_input_token_cnt

    def truncate_text(self, text, max_tokens, tokenizer) -> str:
        # 按句子分割
        sentences = re.split(r'([。！？.!?]+)', text)
        
        result = []
        current_tokens = 0
        
        for i in range(0, len(sentences), 2):
            # 拼接标点符号
            if i + 1 < len(sentences):
                sentence = sentences[i] + sentences[i + 1]
            else:
                sentence = sentences[i]
            
            sentence_tokens = len(tokenizer.encode(sentence))
            
            if current_tokens + sentence_tokens <= max_tokens:
                result.append(sentence)
                current_tokens += sentence_tokens
            else:
                # # 如果还有空间,截断当前句子
                # if current_tokens < max_tokens * 0.9:
                #     remaining_tokens = max_tokens - current_tokens
                #     truncated = SimplifiedTokenProcessor.truncate_by_estimated_tokens(
                #         sentence, 
                #         remaining_tokens
                #     )
                #     result.append(truncated)
                break
        
        return ''.join(result)

    def get_prompts(self, **kwargs):
        tokenizer = kwargs['tokenizer']
        format_version = kwargs['format_version']
        system_prompt = kwargs['system_prompt']
        document = kwargs['document']
        query = kwargs['query']

        user_prompt = self.prompts_manager.get_prompts_template('rag_summary')
        user_prompt = user_prompt.replace('{query}', query)
        msg_list = [{'role': 'user', 'content': user_prompt}]

        prompt, _ = self.base_pb.get_prompt_with_system(
            role_name='assistant',
            system=system_prompt,
            messages=msg_list,
            tokenizer=tokenizer,
            format_version=format_version,
            need_latest_msg_list=True,
            max_input_token_cnt=self.max_input_token_cnt,
            hint_mode=False
        )
        cur_token_cnt = len(tokenizer.encode(prompt))

        truncate_document = self.truncate_text(document, self.max_input_token_cnt - cur_token_cnt, tokenizer)
        prompt = prompt.replace('{document}', truncate_document)
        return prompt

