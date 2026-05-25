import os
import sys
import json

from transformers import AutoTokenizer

from .base_full_prompt_builder import ChatRole, BaseFullPromptBuilder


class GptOssFullPromptBuilder(BaseFullPromptBuilder):

    def __init__(self, special_hint_prefix, special_hint_suffix) -> None:
        self.im_start = '<|start|>'
        self.im_end = '<|end|>'
        self.im_message = '<|message|>'
        super().__init__(special_hint_prefix, special_hint_suffix)
    
    def build_system_part(self, system: str):
        return f'{self.im_start}system{self.im_message}{system}{self.im_end}'
    
    def build_predict_prefix(self, role: ChatRole, role_name: str, tokenizer: AutoTokenizer, is_last_prefix:bool=False):
        if role == ChatRole.AI:
            return f'{self.im_start}assistant{self.im_message}'
        else:
            return f'{self.im_start}user{self.im_message}'
    
    def build_loss_suffix(self, role: ChatRole, content: str, role_name: str, tokenizer: AutoTokenizer):
        return f'{content}{self.im_end}'
    
    def get_stop_list(self, tokenizer):
        return [self.im_message, self.im_end, self.im_start]
    