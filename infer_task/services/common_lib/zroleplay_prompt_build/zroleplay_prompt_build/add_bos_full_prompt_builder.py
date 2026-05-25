import os
import sys
import json

from transformers import AutoTokenizer

from .base_full_prompt_builder import ChatRole, BaseFullPromptBuilder

class AddBosFullPromptBuilder(BaseFullPromptBuilder):

    def __init__(self, special_hint_prefix, special_hint_suffix) -> None:
        super().__init__(special_hint_prefix, special_hint_suffix)
    
    def concat_system_and_history(self, system, history, tokenizer: AutoTokenizer):
        return f'{tokenizer.bos_token}{system}{history}'