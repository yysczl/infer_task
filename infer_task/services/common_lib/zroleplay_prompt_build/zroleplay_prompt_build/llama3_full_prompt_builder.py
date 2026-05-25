import os
import sys
import json

from transformers import AutoTokenizer

from .base_full_prompt_builder import ChatRole, BaseFullPromptBuilder

class Llama3FullPromptBuilder(BaseFullPromptBuilder):

    def __init__(self, special_hint_prefix, special_hint_suffix) -> None:
        super().__init__(special_hint_prefix, special_hint_suffix)
    
    def build_system_part(self, system: str):
        return f'<|start_header_id|>system<|end_header_id|>\n\n{system}<|eot_id|>'
    
    def build_predict_prefix(self, role: ChatRole, role_name: str, tokenizer: AutoTokenizer):
        if role == ChatRole.AI:
            return f'<|start_header_id|>{role_name}<|end_header_id|>\n\n' 
        else:
            return f'<|start_header_id|>User<|end_header_id|>\n\n'
    
    def build_loss_suffix(self, role: ChatRole, content: str, role_name: str, tokenizer: AutoTokenizer):
        return f'{content}<|eot_id|>'