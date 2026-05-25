from abc import abstractmethod
import re
from functools import lru_cache
from typing import Optional,Dict,List

@lru_cache(maxsize=120)
def _compile_split_pattern(splitors_tuple: tuple) -> re.Pattern:
    """编译并缓存正则表达式, 防止出现重复编译正则表达式出现性能问题"""
    pattern = '|'.join(map(re.escape, splitors_tuple))
    return re.compile(f'({pattern})')

def split_string(raw_str: str, splitors: List[str]) -> List[str]:
    """
    优化版本：简单的缓存策略
    """
    if not raw_str:
        return []
    
    if not splitors:
        return list(raw_str)
    
    # 转换为可哈希的元组用于缓存
    splitors_tuple = tuple(sorted(splitors))  # 排序确保缓存键一致
    
    compiled_pattern = _compile_split_pattern(splitors_tuple)
    parts = compiled_pattern.split(raw_str)
    parts = [part for part in parts if part]
    
    result = []
    for part in parts:
        if part in splitors:  # 注意：使用原始列表检查
            result.append(part)
        else:
            result.extend(list(part))
    
    return result

class FSMParserContext:
    """解析上下文，管理共享数据"""
    def __init__(self, start_token: str, end_token: str):
        self.reasoning_parts = []
        self.reflect_parts = []
        self.total_parts =[]# 包含所有输入进来的token, 包括了start_token和end_token
        self.start_token = start_token
        self.end_token = end_token
        self.state_map :Dict[str, FSMState] = {
            'think_before_start': think_before_start_state(),
            'start': start_state(),
            'reflect': reflect_state(),
            'init': init_stat(),
            'end': end_state(),
            'think_after_end': think_after_end_state(),
            'invalid': invalid_state(),
        }

class FSMState:
    @abstractmethod
    def process_token(self, token: str, context: FSMParserContext) -> tuple['FSMState', Optional[str], Optional[str]]:
        """
        Returns:
            tuple[FSMState,Optional[str],Optional[str]]: (next_state, reasoning_content_delta_token, cot_budget_reflect_delta_token)
        """
        pass

class think_before_start_state(FSMState):
    def process_token(self, token: str, context: FSMParserContext) -> tuple[FSMState, Optional[str], Optional[str]]:
        if token:
            context.total_parts.append(token)
        if token == context.start_token:
            return  context.state_map['start'], None, None
        elif token == context.end_token:
            return context.state_map['invalid'], token, None #转移到invalid状态之后, 直接把当前及后面所有token都当做是reasoing内容就是了
        else: #normal token
            context.reasoning_parts.append(token)
            return context.state_map['think_before_start'], token, None

class start_state(FSMState):
    def process_token(self, token: str, context: FSMParserContext) -> tuple[FSMState, Optional[str], Optional[str]]:
        if token:
            context.total_parts.append(token)
        if token == context.start_token:
            return context.state_map['invalid'], token, None #转移到invalid状态之后, 直接把当前及后面所有token都当做是reasoing内容就是了
        elif token == context.end_token:
            return context.state_map['end'], None, None
        else: # normal token
            context.reflect_parts.append(token)
            return context.state_map['reflect'], None, token

class reflect_state(FSMState):
    def process_token(self, token: str, context: FSMParserContext) -> tuple[FSMState, Optional[str], Optional[str]]:
        if token:
            context.total_parts.append(token)
        if token == context.start_token:
            return context.state_map['invalid'], token, None #转移到invalid状态之后, 直接把当前及后面所有token都当做是reasoing内容就是了
        elif token == context.end_token:
            return context.state_map['end'], None, None
        else: # normal token
            context.reflect_parts.append(token)
            return context.state_map['reflect'], None, token

class init_stat(FSMState):
    def process_token(self, token: str, context: FSMParserContext) -> tuple[FSMState, Optional[str], Optional[str]]:
        if token:
            context.total_parts.append(token)
        if token == context.start_token:
            return context.state_map['start'], None, None
        elif token == context.end_token:
            return context.state_map['invalid'], token, None #转移到invalid状态之后, 直接把当前及后面所有token都当做是reasoing内容就是了
        else: # normal token
            context.reasoning_parts.append(token)
            return context.state_map['think_before_start'], token, None
        
class end_state(FSMState):
    def process_token(self, token: str, context: FSMParserContext) -> tuple[FSMState, Optional[str], Optional[str]]:
        if token:
            context.total_parts.append(token)
        if token == context.start_token:
            return context.state_map['start'], None, None
        elif token == context.end_token:
            return context.state_map['invalid'], token, None #转移到invalid状态之后, 直接把当前及后面所有token都当做是reasoing内容就是了        
        else: # normal token
            context.reasoning_parts.append(token)
            return context.state_map['think_after_end'], token, None
        
class think_after_end_state(FSMState):
    def process_token(self, token: str, context: FSMParserContext) -> tuple[FSMState, Optional[str], Optional[str]]:
        if token:
            context.total_parts.append(token)
        if token == context.start_token:
            return context.state_map['start'], None, None
        elif token == context.end_token:
            return context.state_map['invalid'], token, None #转移到invalid状态之后, 直接把当前及后面所有token都当做是reasoing内容就是了        
        else: # normal token
            context.reasoning_parts.append(token)
            return context.state_map['think_after_end'], token, None
        

class invalid_state(FSMState):
    def process_token(self, token: str, context: FSMParserContext) -> tuple[FSMState, Optional[str], Optional[str]]:
        if token:
            context.total_parts.append(token)
        return context.state_map['invalid'], token, None #转移到invalid状态之后, 直接把当前及后面所有token都当做是reasoing内容就是了        

class FSMParser:
    def __init__(self, start_token: str, end_token: str):
        self.context = FSMParserContext(start_token=start_token ,end_token=end_token)
        self.current_state = self.context.state_map['init']

    def process_token(self, token: str):
        """
        Returns:
            tuple[Optional[str],Optional[str]]: (reasoning_content_delta_token, cot_budget_reflect_delta_token)
        """
        self.current_state, _, _ = self.current_state.process_token(token, self.context)
        # return reasoning_content_delta_token, cot_budget_reflect_delta_token

    def is_final_state_in_invalid_state_list(self) -> bool:
        context = self.context
        if self.current_state not in [context.state_map['think_after_end'], context.state_map['end'], context.state_map['init']]:
            # 处于未闭合状态，说明不合法
            return True
        return False

    def get_final_result(self) -> tuple[Optional[str],Optional[str]]:
        '''
        Returns:
            tuple[Optional[str], Optional[str]]: (reasoning_content, cot_budget_reflect)
        '''
        if self.is_final_state_in_invalid_state_list():
            return ''.join(self.context.total_parts) or None, None
        else:
            return ''.join(self.context.reasoning_parts) or None, ''.join(self.context.reflect_parts) or None

    """
        注意, 这个在流式场景使用的时候, 由于无法提前获得整个字符串, 只能一个一个获得token, 
        所以假设输入的case的格式完全合法的话, 整个解析就没问题, 假如格式不合法, 就从检测到不合法的那个为止开始及以后的所有内容都是reasoing content
    """
    def get_delta_result_for_stream(self, token: str) -> tuple[Optional[str], Optional[str]]:
        """
        Returns:
            tuple[Optional[str], Optional[str]]: (reasoning_content_delta, cot_budget_reflect_delta)
        """
        
        self.current_state, reasoning_content_delta_token, cot_budget_reflect_delta_token = self.current_state.process_token(token, self.context)
        return reasoning_content_delta_token, cot_budget_reflect_delta_token

def parse_reasoning_content(start_token: str, end_token: str, raw_reasoning_content: str) -> tuple[Optional[str], Optional[str]]:
    '''
    解析 raw_reasoning content，提取出 cot_budget_reflect 和 reasoning_content
    Args:
        start_token: cot_budget_reflect 的开始token
        end_token: cot_budget_reflect 的结束token
        raw_reasoning_content: 原始的 reasoning content 字符串
    Returns:
        tuple[Optional[str], Optional[str]]: (reasoning_content, cot_budget_reflect)
    '''
    raw_reasoning_content_tokens = split_string(raw_reasoning_content, [start_token, end_token])

    fsm = FSMParser(start_token=start_token, end_token=end_token)

    for token in raw_reasoning_content_tokens:
        fsm.process_token(token)
    
    
    final_reasoning_content, final_cot_budget_reflect = fsm.get_final_result()
    return final_reasoning_content ,final_cot_budget_reflect

def stream_parse_reasoning_content(start_token: str, end_token: str, raw_reasoning_content: str) -> tuple[Optional[str], Optional[str]]:
    '''
    用流式的方法 解析 raw_reasoning content，提取出 cot_budget_reflect 和 reasoning_content, 这个只是个case 演示是怎么流式解析的, 平常不要用这个方法
    Args:
        start_token: cot_budget_reflect 的开始token
        end_token: cot_budget_reflect 的结束token
        raw_reasoning_content: 原始的 reasoning content 字符串
    Returns:
        tuple[Optional[str], Optional[str]]: (reasoning_content, cot_budget_reflect)
    '''
    raw_reasoning_content_tokens = split_string(raw_reasoning_content, [start_token, end_token])

    final_reasoning_content, final_cot_budget_reflect = "", ""

    fsm = FSMParser(start_token=start_token, end_token=end_token)
    for token in raw_reasoning_content_tokens:
        reasoning_content_delta, cot_budget_reflect_delta = fsm.get_delta_result_for_stream(token)
        final_reasoning_content += (reasoning_content_delta or "")
        final_cot_budget_reflect += (cot_budget_reflect_delta or "")

    return final_reasoning_content or None, final_cot_budget_reflect or None

if __name__ == "__main__":
    start_token, end_token = "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>" 
    raw_reasoning_content = "<seed:cot_budget_reflect>I have"
    final_reasoning_content ,final_cot_budget_reflect = stream_parse_reasoning_content(start_token, end_token, raw_reasoning_content)
    print(final_reasoning_content, final_cot_budget_reflect)