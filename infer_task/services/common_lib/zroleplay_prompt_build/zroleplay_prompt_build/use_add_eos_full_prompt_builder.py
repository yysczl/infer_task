import os
import sys
import json

from transformers import AutoTokenizer

from .base_full_prompt_builder import ChatRole, BaseFullPromptBuilder

class UserAddEosFullPromptBuilder(BaseFullPromptBuilder):

    def __init__(self, special_hint_prefix, special_hint_suffix) -> None:
        super().__init__(special_hint_prefix, special_hint_suffix)
    
    def build_loss_suffix(self, role: ChatRole, content: str, role_name: str, tokenizer: AutoTokenizer):
        return f' {content}{tokenizer.eos_token}'