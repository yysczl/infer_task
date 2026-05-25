import os
import sys
import json

from transformers import AutoTokenizer

from .base_full_prompt_builder import ChatRole, BaseFullPromptBuilder


class SeedOssFullPromptBuilder(BaseFullPromptBuilder):

    def __init__(self, special_hint_prefix, special_hint_suffix) -> None:
        self.im_start = '<seed:bos>'
        self.im_end = '<seed:eos>'
        super().__init__(special_hint_prefix, special_hint_suffix)
    
    def build_system_part(self, system: str):
        return f'{self.im_start}system\n{system}{self.im_end}'
    
    def build_predict_prefix(self, role: ChatRole, role_name: str, tokenizer: AutoTokenizer, is_last_prefix:bool=False):
        if role == ChatRole.AI:
            return f'\n{self.im_start}assistant\n'
        else:
            return f'\n{self.im_start}user\n'
    
    def build_loss_suffix(self, role: ChatRole, content: str, role_name: str, tokenizer: AutoTokenizer):
        return f'{content}{self.im_end}'
    