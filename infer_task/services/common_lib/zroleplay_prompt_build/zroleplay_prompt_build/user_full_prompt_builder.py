import os
import sys
import json
from typing import List, Mapping
from enum import Enum

from transformers import AutoTokenizer

from .base_full_prompt_builder import ChatRole, BaseFullPromptBuilder

class UserFullPromptBuilder(BaseFullPromptBuilder):

    def build_loss_suffix(self, role:ChatRole, content:str, role_name:str, tokenizer:AutoTokenizer):
        if role == ChatRole.HM:
            return f' {content}{tokenizer.eos_token}'
        else:
            return f' {content}'
    