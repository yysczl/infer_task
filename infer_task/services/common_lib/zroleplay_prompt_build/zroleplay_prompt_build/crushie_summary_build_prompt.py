from audioop import add
import json
import os

from .build_prompt import PromptBuilder

base_dir = os.path.dirname(__file__)
prompts_templates_dir = os.path.join(base_dir, 'data', 'crushie_summary_prompts_templates')

class CrushieSummaryPromptsManager(object):

    def __init__(self, base_dir=prompts_templates_dir):
        self.base_dir = base_dir
        self.prompts_templates = {}
        self._load_all_prompts()
    
    def _load_all_prompts(self):
        for file in os.listdir(self.base_dir):
            with open(os.path.join(self.base_dir, file), 'r') as f:
                self.prompts_templates[file] = f.read()
    
    def get_prompts_template(self, prompt_name:str):
        base_name = f'{prompt_name}.prompt'
        if base_name in self.prompts_templates:
            return self.prompts_templates[base_name]
        raise ValueError(f'prompt_name {prompt_name} not found')


class CrushieSummaryPromptBuilder(object):
    def __init__(self, prompts_name='0512_v1_online', max_input_token_cnt=12000):
        self.base_pb = PromptBuilder()
        self.prompts_name = prompts_name
        self.prompts_manager = CrushieSummaryPromptsManager()
        self.max_input_token_cnt = max_input_token_cnt
        self.system_prompt = "You are a helpful summary assistant."
    
    def get_default_value(self, key, kwargs, default_value=""):
        val = kwargs.get(key, default_value)
        return val if val is not None else default_value
    
    def format_message_row(self, role_name, msg):
        if msg['role'] == 'user':
            return '{nickname}:' + msg['content'] + '\n'
        else:
            return f'[{role_name}]:' + msg['content'] + '\n' # 处理训练数据的时候忘了移除中括号
    
    def format_message_history(self, role_name, messages, tokenizer, valid_token_cnt):
        row_list = []
        add_token_cnt = 0
        for i in range(len(messages) - 1, -1, -1):
            msg = messages[i]
            row = self.format_message_row(role_name, msg)
            token_cnt = len(tokenizer.encode(row))
            if token_cnt > valid_token_cnt:
                break
            valid_token_cnt -= token_cnt
            row_list.append(row)
            add_token_cnt += token_cnt
        row_list.reverse()
        return ''.join(row_list)[:-1], add_token_cnt # 去掉最后一个换行符

    def format_recent_notes_or_memory(self, rows, tokenizer, valid_token_cnt):
        row_list = []
        add_token_cnt = 0
        for i in range(len(rows) - 1, -1, -1):
            row = rows[i] + '\n'
            token_cnt = len(tokenizer.encode(row))
            if token_cnt > valid_token_cnt:
                break
            valid_token_cnt -= token_cnt
            row_list.append(row)
            add_token_cnt += token_cnt
        row_list.reverse()
        return ''.join(row_list)[:-1], add_token_cnt # 去掉最后一个换行符

    def format_memory_prompt(self, base_prompt, **kwargs):
        """
            使用的变量:language, history
        """
        tokenizer = kwargs['tokenizer']
        role_name = kwargs['name']
        messages = kwargs['messages'][-20:] # 最近10轮对话

        base_prompt = base_prompt.replace('{{.language}}', kwargs['language'])
        cur_token_cnt = len(tokenizer.encode(base_prompt))

        history, add_token_cnt = self.format_message_history(role_name, messages, tokenizer, self.max_input_token_cnt - cur_token_cnt)
        base_prompt = base_prompt.replace('{{.history}}', history)
        return base_prompt
    
    def format_notes_prompt(self, base_prompt, **kwargs):
        """
            使用的变量:language, history, latest_history, recent_notes
        """
        tokenizer = kwargs['tokenizer']
        role_name = kwargs['name']
        messages = kwargs['messages'][-20:] # 最近10轮对话
        notes = kwargs['notes'][-20:] # 最近20条笔记

        base_prompt = base_prompt.replace('{{.language}}', kwargs['language'])
        cur_token_cnt = len(tokenizer.encode(base_prompt))

        latest_history, add_token_cnt = self.format_message_history(role_name, messages[-2:], tokenizer, self.max_input_token_cnt - cur_token_cnt)
        base_prompt = base_prompt.replace('{{.latest_history}}', latest_history)
        cur_token_cnt += add_token_cnt

        history, add_token_cnt = self.format_message_history(role_name, messages, tokenizer, self.max_input_token_cnt - cur_token_cnt)
        base_prompt = base_prompt.replace('{{.history}}', history)
        cur_token_cnt += add_token_cnt

        recent_notes, add_token_cnt = self.format_recent_notes_or_memory(notes, tokenizer, self.max_input_token_cnt - cur_token_cnt)
        base_prompt = base_prompt.replace('{{.recent_notes}}', recent_notes)
        return base_prompt

    
    def format_diary_prompt(self, base_prompt, **kwargs):
        """
            使用的变量:language, name, age, job, narrative, basic_setting, personality, example
            按照聊天消息数判断用history或memory
        """
        tokenizer = kwargs['tokenizer']
        role_name = kwargs['name']
        messages = kwargs['messages'][-60:]
        memory = kwargs.get('memory', [])

        base_prompt = base_prompt.replace('{{.language}}', kwargs['language'])
        base_prompt = base_prompt.replace('{{.name}}', kwargs['name'])
        base_prompt = base_prompt.replace('{{.age}}', kwargs['age'])
        base_prompt = base_prompt.replace('{{.job}}', self.get_default_value('job', kwargs, ''))
        base_prompt = base_prompt.replace('{{.narrative}}', self.get_default_value('narrative', kwargs, ''))
        base_prompt = base_prompt.replace('{{.basic_setting}}', self.get_default_value('basic_setting', kwargs, ''))
        base_prompt = base_prompt.replace('{{.personality}}', self.get_default_value('personality', kwargs, ''))
        base_prompt = base_prompt.replace('{{.example}}', self.get_default_value('example', kwargs, ''))
        cur_token_cnt = len(tokenizer.encode(base_prompt))

        if not memory:
            history, add_token_cnt = self.format_message_history(role_name, messages, tokenizer, self.max_input_token_cnt - cur_token_cnt)
            base_prompt = base_prompt.replace('{{.history}}', history)
            base_prompt = base_prompt.replace('<memory>{{.memory}}</memory>\n', '')
        else:
            recent_memory, add_token_cnt = self.format_recent_notes_or_memory(memory, tokenizer, self.max_input_token_cnt - cur_token_cnt)
            base_prompt = base_prompt.replace('{{.memory}}', recent_memory)
            base_prompt = base_prompt.replace('<history>{{.history}}</history>\n', '')
        
        return base_prompt

    
    def format_littlenote_prompt(self, base_prompt, **kwargs):
        """
            使用的变量:language, name, age, job, narrative, basic_setting, personality, example, history, memory
        """
        tokenizer = kwargs['tokenizer']
        role_name = kwargs['name']
        messages = kwargs['messages'][-20:]
        memory = kwargs['memory'][-2:]

        base_prompt = base_prompt.replace('{{.language}}', kwargs['language'])
        base_prompt = base_prompt.replace('{{.name}}', kwargs['name'])
        base_prompt = base_prompt.replace('{{.age}}', kwargs['age'])
        base_prompt = base_prompt.replace('{{.job}}', self.get_default_value('job', kwargs, ''))
        base_prompt = base_prompt.replace('{{.narrative}}', self.get_default_value('narrative', kwargs, ''))
        base_prompt = base_prompt.replace('{{.basic_setting}}', self.get_default_value('basic_setting', kwargs, ''))
        base_prompt = base_prompt.replace('{{.personality}}', self.get_default_value('personality', kwargs, ''))
        base_prompt = base_prompt.replace('{{.example}}', self.get_default_value('example', kwargs, ''))
        cur_token_cnt = len(tokenizer.encode(base_prompt))

        recent_memory, add_token_cnt = self.format_recent_notes_or_memory(memory, tokenizer, self.max_input_token_cnt - cur_token_cnt)
        base_prompt = base_prompt.replace('{{.memory}}', recent_memory)
        cur_token_cnt += add_token_cnt

        history, add_token_cnt = self.format_message_history(role_name, messages, tokenizer, self.max_input_token_cnt - cur_token_cnt)
        base_prompt = base_prompt.replace('{{.history}}', history)
        return base_prompt

    def get_prompts(self, **kwargs):
        task = kwargs['task']

        prompt = self.prompts_manager.get_prompts_template(task)

        # 这里用了原ploy对话格式，拼接相应模板后再做变量填充
        prompt = f'{self.system_prompt}\n[User]: {prompt}\n[assistant]:'

        if task == 'memory':
            prompt = self.format_memory_prompt(prompt, **kwargs)
        elif task == 'notes':
            prompt = self.format_notes_prompt(prompt, **kwargs)
        elif task == 'diary':
            prompt = self.format_diary_prompt(prompt, **kwargs)
        else:
            prompt = self.format_littlenote_prompt(prompt, **kwargs)

        return prompt

