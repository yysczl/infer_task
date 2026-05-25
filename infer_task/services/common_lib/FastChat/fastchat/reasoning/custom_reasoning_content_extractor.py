# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project

from abc import abstractmethod
from collections.abc import Sequence
from typing import Optional,Union
from vllm.transformers_utils.tokenizer import AnyTokenizer
from vllm.entrypoints.openai.protocol import (ChatCompletionRequest,
                                              ResponsesRequest)

# from FastChat.fastchat.


class CustomReasoningContentExtractor:
    """
    将思考内容提取逻辑从解析器中抽离出来，作为可复用组件。
    只依赖于 start_token_id / end_token_id / start_token / end_token。
    """
    def __init__(self, start_token: str, end_token: str, start_token_id: int, end_token_id: int):
        self.start_token = start_token
        self.end_token = end_token
        self.start_token_id = start_token_id
        self.end_token_id = end_token_id

        # TODO 补个单测
    def extract_reasoning_content_with_token_ids(

            self, model_output: str, completion_token_ids: Sequence[int], finished_reason: Optional[str]
    ) -> tuple[Optional[str], Optional[str]]:
        """
        使用该方法有个前提，<think>必须出现在文本开头位置，如果出现在中间部分，会出现异常
        使用token_id和文本判断是否生产出对应的<think>和</think>
        因为<think>和</think>并不是在产生对应token_id时直接生产的，而是先产生token_id然后一部分一部分产生
        因此使用token_id判断是否要进行思考内容，然后使用<think>和</think>进行文本切割
        """
        # 如果<think>的tokenid不在生成的token_ids中，直接返回
        if not self.start_token_id in completion_token_ids:
            return None, model_output
        
        # 有<think>的token_id，尝试用<think>进行字符串分割
        model_output_parts = model_output.partition(self.start_token)
        if not model_output_parts[1]:
            if finished_reason is not None:
                # 如果有思考的token，但是<think>未生产完成就结束，直接将文本返回
                return None, model_output
            #没有得到分割，说明<think>未生成完整且文本未结束，不返回任何内容
            return None, None
        model_output = model_output_parts[2]
        # 如果</think>的token_id不存在于生成的结果中，说明当权都是reasoning内容
        if self.end_token_id not in completion_token_ids:
            return model_output, None

        # 分割reasoning内容和正式文本内容
        reasoning_content, end_token, content = model_output.partition(
            self.end_token)
        # 如果没有找到</think>字符串，则删除reasoning后缀的</think>前缀部分，比如删掉</thi，content返回None
        if not end_token:
            for i in range(1, len(self.end_token)):
                if model_output.endswith(self.end_token[:i]):
                    return model_output[:-i], None

        final_content = content or None
        return reasoning_content, final_content