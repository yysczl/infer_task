#!/usr/bin/env python3
# -*- coding: utf-8 -*-


class SystemLengthController(object):
    def __init__(self) -> None:
        '''
            1. 如果len(角色背景+示例对话) > 1600, 而len(角色背景) <= 1600，只保留角色背景.
            2. 如果len(角色背景+示例对话) > 1600, 而len(角色背景) > 1600，只保留 1600 截断后的角色背景.
            这里由于模板长度约为200, 长度限制改为1400
            
            2024.03.01更新: 加入history_summary, 在history_summary token数小于200的情况下，优先截断background
            2025.07.02更新: 如果使用history_summary, 长度限制改为2400, 否则仍然为1400
        '''
        self.total_tokens_limit = 1400
        self.total_tokens_limit_using_history_summary = 2400
        self.history_summary_tokens_limit = 1200

    def truncate_summary(self, history_summary, tokenizer):
        history_summary_tokens = tokenizer.encode(history_summary)
        if len(history_summary_tokens) > self.history_summary_tokens_limit:
            return tokenizer.decode(history_summary_tokens[1: self.history_summary_tokens_limit])
        return history_summary

    def control_length(self, system_role, system_role_m, few_shot, history_summary, tokenizer):
        history_summary = self.truncate_summary(history_summary, tokenizer)
        system_role_tokens = tokenizer.encode(system_role)
        system_role_m_tokens = tokenizer.encode(system_role_m)
        few_shot_tokens = tokenizer.encode(few_shot)
        history_summary_tokens = tokenizer.encode(history_summary)

        total_tokens_limit = self.total_tokens_limit_using_history_summary if history_summary != '' else self.total_tokens_limit
        
        if len(system_role_tokens) + len(system_role_m_tokens) + len(few_shot_tokens) + len(history_summary_tokens) <= total_tokens_limit:
            return system_role, system_role_m, few_shot, history_summary
        if len(system_role_tokens) + len(system_role_m_tokens) + len(history_summary_tokens) <= total_tokens_limit:
            return system_role, system_role_m, '', history_summary
        else:
            if system_role_m == '':
                end_idx = max(total_tokens_limit - len(history_summary_tokens), self.history_summary_tokens_limit)
                return tokenizer.decode(system_role_tokens[1: end_idx]), '', '', history_summary
            else:
                del_len = (len(system_role_tokens) + len(system_role_m_tokens) - total_tokens_limit) // 2 + 1
                system_role = tokenizer.decode(system_role_tokens[1: -del_len])
                system_role_m = tokenizer.decode(system_role_m_tokens[1: -del_len])
                return system_role, system_role_m, '', history_summary
