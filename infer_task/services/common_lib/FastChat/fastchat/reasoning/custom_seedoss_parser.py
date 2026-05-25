# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright contributors to the vLLM project

from abc import abstractmethod
import re
from typing import Optional, Sequence, Union
from vllm.reasoning.abs_reasoning_parsers import ReasoningParserManager
from vllm.reasoning.seedoss_reasoning_parser import SeedOSSReasoningParser
from vllm.entrypoints.openai.protocol import (DeltaMessage)
from fastchat.reasoning.custom_reasoning_content_extractor import CustomReasoningContentExtractor
from fastchat.reasoning.fsm_parser import parse_reasoning_content,FSMParser,stream_parse_reasoning_content,split_string
from vllm.transformers_utils.tokenizer import AnyTokenizer
from vllm.entrypoints.openai.protocol import (ChatCompletionRequest,
                                              ResponsesRequest)


@ReasoningParserManager.register_module("custom_seed_oss")
class CustomSeedOSSReasoningParser(SeedOSSReasoningParser):
    """Custom SeedOSS reasoning parser that uses a custom content extractor."""

    def __init__(self, tokenizer: AnyTokenizer, *args, **kwargs):
        super().__init__(tokenizer, *args, **kwargs)

        # 用组合：把逻辑交给 extractor
        self._extractor :CustomReasoningContentExtractor = CustomReasoningContentExtractor(
            start_token=self.start_token,
            end_token=self.end_token,
            start_token_id=self.start_token_id,
            end_token_id=self.end_token_id,
        )
        self._fsm_for_stream = FSMParser(self.cot_budget_reflect_start_token, self.cot_budget_reflect_end_token)
    
    @property
    def cot_budget_reflect_start_token(self) -> str:
        """The token that starts reasoning content."""
        return "<seed:cot_budget_reflect>"

    @property
    def cot_budget_reflect_end_token(self) -> str:
        """The token that ends reasoning content."""
        return "</seed:cot_budget_reflect>"

    def extract_reasoning_content_with_token_ids(
        self, model_output: str, completion_token_ids: Sequence[int], finished_reason: Optional[str]
    ) -> tuple[Optional[str], Optional[str]]:
        raw_reasoning_content, final_content =self._extractor.extract_reasoning_content_with_token_ids(
            model_output, completion_token_ids, finished_reason
        )

        if not raw_reasoning_content:
            return raw_reasoning_content,final_content

        final_reasoning_content ,final_cot_budget_reflect = stream_parse_reasoning_content(self.cot_budget_reflect_start_token, self.cot_budget_reflect_end_token, raw_reasoning_content)
        # print("ggs debug model_output:", model_output)
        # print("ggs debug raw_reasoning_content:", raw_reasoning_content, "start_token", self.cot_budget_reflect_start_token, "end_token", self.cot_budget_reflect_end_token)
        # print("ggs debug final_reasoning_content:", final_reasoning_content)
        # print("ggs debug final_content:", final_content)
        # print("ggs debug final_cot_budget_reflect", final_cot_budget_reflect)
        return final_reasoning_content, final_content
    
    """
    non think mode 下 deepseek r1和seed oss 的raw out example
    deepseek r1:    '<think>\n\n</think>\n\n你好！很高兴见到你，有什么我可以帮忙的吗？'
    seed oss:    '\n\n你好！有什么我可以帮你的吗？'

    可见 deepseekd r1 即使关闭think, 依然会给出包含空内容的think标签, 而 seed oss 则不会给出think标签
    因此 SeedOSSReasoningParser 没有重写 BaseThinkingReasoningParser 的 extract_reasoning_content 方法 是不对的
    这里重写一下, 直接抄qwen3的代码就行

    但是还有一个问题, seed oss在think mode下的 example
    '<seed:think><seed:cot_budget_reflect>I have used 174 tokens, and there are 26 tokens remaining for use.</seed:cot_budget_reflect>\n
    好的，用户发来“你好？”，看起来是一个简单的问候。首先，我需要确认用户的需求是什么。可能他们只是想打个招呼，或者有后续的问题。
    接下来，我应该用友好的语气回应，同时保持开放性，鼓励他们提出更多问题。要注意中文的表达习惯，使用合适的标点符号，比如问号和感叹号，让回复看起来更自然。
    另外，用户可能希望得到一个快速的回应，所以保持简洁但温暖。还要考虑用户可能的背景，比如是否是第一次使用这个服务，是否需要帮助。
    最后，确保回复符合公司的指导方针，不涉及敏感内容，保持专业和友好。总结下来，回复应该是：“你好！有什么我可以帮你的吗？”这样既回应了问候，又提供了进一步的帮助，
    符合用户的需求。</seed:think>\n\n你好！有什么我可以帮你的吗？'

    think标签内容里会周期性的出现 cot_budget_reflect 标签内容, 做反思用, 防止思考内容过长超过thinking_budget, 这部分的内容应该剔除出返回给用户的reasoning内容之外
    """
    def extract_reasoning_content(
        self, model_output: str, request: Union[ChatCompletionRequest,
                                                ResponsesRequest]
    ) -> tuple[Optional[str], Optional[str]]:
        # 先走官方逻辑
        raw_reasoning_content, content = super().extract_reasoning_content(model_output=model_output, request=request)

        # SeedOSS 在 non-think mode 下不会输出 think 标签
        # 官方逻辑会把整个输出当作 reasoning_content，content 为 None
        # 这里需要修正：如果没有 think 标签，说明是 non-think mode，应该交换
        if content is None and self.start_token not in model_output:
            return "", raw_reasoning_content
        
        # cot_budget_reflect 可以留作debug用, 或者是以后想在协议里返回也行, 先暂时不用
        reasoning_content, cot_budget_reflect = parse_reasoning_content(self.cot_budget_reflect_start_token, self.cot_budget_reflect_end_token, raw_reasoning_content or "")
        return reasoning_content or "", content #reasoning_content空的话一直给空字符串, 组里代码和vllm官方也是这么实现的

    def extract_reasoning_content_streaming(
        self,
        previous_text: str,
        current_text: str,
        delta_text: str,
        previous_token_ids: Sequence[int],
        current_token_ids: Sequence[int],
        delta_token_ids: Sequence[int],
    ) -> Union[DeltaMessage, None]:
        deltaMessage :Union[DeltaMessage, None] = super().extract_reasoning_content_streaming(
            previous_text=previous_text,
            current_text=current_text,
            delta_text=delta_text,
            previous_token_ids=previous_token_ids,
            current_token_ids=current_token_ids,
            delta_token_ids=delta_token_ids
        )

        raw_reasoning_content = ""
        if deltaMessage:
            raw_reasoning_content = deltaMessage.reasoning_content

        if not raw_reasoning_content:
            return deltaMessage #直接返回父类解析方法返回的结果

        raw_reasoning_content_tokens = split_string(raw_reasoning_content,
                                                    [self.cot_budget_reflect_start_token,
                                                    self.cot_budget_reflect_end_token])

        final_reasoning_content, final_cot_budget_reflect = "", ""

        for token in raw_reasoning_content_tokens:
            reasoning_content_delta, cot_budget_reflect_delta = self._fsm_for_stream.get_delta_result_for_stream(token)
            final_reasoning_content += (reasoning_content_delta or "")
            final_cot_budget_reflect += (cot_budget_reflect_delta or "")
        
        deltaMessage.reasoning_content = final_reasoning_content or "" #reasoning_content空的话一直给空字符串, 组里代码和vllm官方也是这么实现的
        return deltaMessage
