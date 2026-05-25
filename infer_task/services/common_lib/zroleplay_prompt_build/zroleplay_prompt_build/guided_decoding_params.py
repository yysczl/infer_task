#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# examples:
    # from zroleplay_prompt_build.guided_decoding_params import GuidedDecodingParamsBuilder
    # self.guided_decoding_params = GuidedDecodingParamsBuilder().get_guided_decoding_params('inspiration_250912_v1')
# By heerfeng 250912 

class GuidedDecodingParamsBuilder():
    def __init__(self) -> None:
        self.schema = {
            'inspiration_250912_v1': {
                "type": "object",
                "properties": {
                    "A": {"type": "string", "description": "第一个回复选项"},
                    "B": {"type": "string", "description": "第二个回复选项"},
                    "C": {"type": "string", "description": "第三个回复选项"},
                    "D": {"type": "string", "description": "第四个回复选项"},
                    "E": {"type": "string", "description": "第五个回复选项"}
                },
                "required": ["A", "B", "C", "D", "E"],
                "additionalProperties": False
            },
            'inspiration_250926_v1.5': {
                "type": "object",
                "properties": {
                    "A": {"type": "string", "description": "第一个回复选项"},
                    "B": {"type": "string", "description": "第二个回复选项"},
                    "C": {"type": "string", "description": "第三个回复选项"},
                },
                "required": ["A", "B", "C"],
                "additionalProperties": False
            }
        }
        
    def get_guided_decoding_params(self, schema_version:str):
        return self.schema[schema_version]