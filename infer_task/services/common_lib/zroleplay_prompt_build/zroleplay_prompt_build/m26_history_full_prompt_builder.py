import os
import sys
import json

from transformers import AutoTokenizer

from .base_full_prompt_builder import ChatRole, BaseFullPromptBuilder

class M26HistoryFullPromptBuilder(BaseFullPromptBuilder):

    def __init__(self, special_hint_prefix, special_hint_suffix) -> None:
        super().__init__(special_hint_prefix, special_hint_suffix)
    
    def build_loss_suffix(self, role: ChatRole, content: str, role_name: str, tokenizer: AutoTokenizer):
        if role == ChatRole.AI:
            return f' {content}</s>'
        else:
            return f' {content}'
    
    def concat_system_and_history(self, system, history, tokenizer: AutoTokenizer):
        return f'{system}\n---{history}'