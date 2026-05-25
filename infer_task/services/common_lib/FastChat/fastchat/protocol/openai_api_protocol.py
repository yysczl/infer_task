import time
from typing import Annotated, Any, Dict, List, Literal, Optional, Union

import shortuuid
from pydantic import BaseModel, Field
from fastchat.serve.openai.protocol import UsageInfo

class ErrorResponse(BaseModel):
    object: str = "error"
    message: str
    code: int


class ModelPermission(BaseModel):
    id: str = Field(default_factory=lambda: f"modelperm-{shortuuid.random()}")
    object: str = "model_permission"
    created: int = Field(default_factory=lambda: int(time.time()))
    allow_create_engine: bool = False
    allow_sampling: bool = True
    allow_logprobs: bool = True
    allow_search_indices: bool = True
    allow_view: bool = True
    allow_fine_tuning: bool = False
    organization: str = "*"
    group: Optional[str] = None
    is_blocking: str = False


class ModelCard(BaseModel):
    id: str
    object: str = "model"
    created: int = Field(default_factory=lambda: int(time.time()))
    owned_by: str = "fastchat"
    root: Optional[str] = None
    parent: Optional[str] = None
    permission: List[ModelPermission] = []


class ModelList(BaseModel):
    object: str = "list"
    data: List[ModelCard] = []


# 字段含义include_usage表示是否返回usage，continuous_usage_stats表示是否在所有chunk都返回，false时在DONE数据前返回一个choices为空且有usage的chunk
# vllm在include_usage=True和continuous_usage_stats=True仍然会返回一个空choices且有usage的chunk
# 当前实现为了保持其他业务比如zlm请求前后一致，对于上面的情况不会返回一个空choices且有usage的chunk，后续和业务对齐后可以和vllm实现一致
# 当前zrole业务默认值include_usage=False，continuous_usage_stats=False，其他业务默认include_usage=True，continuous_usage_stats=True
class StreamOptions(BaseModel):
    include_usage: Optional[bool] = True
    continuous_usage_stats: Optional[bool] = False

class ChatCompletionNamedFunction(BaseModel):
    name: str

class ChatCompletionNamedToolChoiceParam(BaseModel):
    function: ChatCompletionNamedFunction
    type: Literal["function"] = "function"

class ChatCompletionRequest(BaseModel):
    model: str
    system_ext: Optional[dict] = None
    messages: Union[str, List[Dict[str, Any]]]
    temperature: Optional[float] = 1.0
    top_p: Optional[float] = 0.7
    repetition_penalty: Optional[float] = None # 1.0
    len_penalty: Optional[float] = None # 0.0
    n: Optional[int] = 1
    min_tokens: Optional[int] = None
    max_tokens: Optional[int] = None
    stop: Optional[Union[str, List[str]]] = None
    stream: Optional[bool] = False
    stream_options: Optional[StreamOptions] = None
    presence_penalty: Optional[float] = None # 0.0
    frequency_penalty: Optional[float] = None # 0.0
    user: Optional[str] = None
    adapter_name: Optional[str] = None
    sticky_session_id: Optional[str] = None
    logprobs: Optional[bool] = None
    top_logprobs: Optional[int] = None
    ignore_eos: Optional[bool] = False
    seed: Optional[int] = None
    enable_thinking: Optional[bool] = False
    thinking_budget: Optional[int] = 0
    tools: Optional[List[Dict[str, Any]]] = None
    tool_choice: Optional[Union[
        Literal["none"],
        Literal["auto"],
        Literal["required"],
        Dict[str, Any],
    ]] = "none"
    chat_template_kwargs: Optional[dict[str, Any]] = Field(
        default=None,
        description=(
            "Additional keyword args to pass to the template renderer. "
            "Will be accessible by the chat template."),
    )


class ChatMessage(BaseModel):
    role: str
    content: Optional[str] = ""
    tool_calls: List[Dict[str, Any]] = Field(default_factory=list)#vllm 的源码里就是默认值为空列表， 抄过来了
    reasoning_content: Optional[str] = ""


class ChatCompletionResponseChoice(BaseModel):
    index: int
    message: ChatMessage
    logprobs: Optional[Dict] = None
    finish_reason: Optional[Literal["stop", "length", "tool_calls"]] = None


class ChatCompletionResponse(BaseModel):
    id: str = Field(default_factory=lambda: f"chatcmpl-{shortuuid.random()}")
    object: str = "chat.completion"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str
    adapter_name: Optional[str] = None
    choices: List[ChatCompletionResponseChoice]
    usage: Optional[UsageInfo]


class DeltaMessage(BaseModel):
    role: Optional[str] = None
    content: Optional[str] = None
    reasoning_content: Optional[str] = None


class ChatCompletionResponseStreamChoice(BaseModel):
    index: int
    delta: DeltaMessage
    logprobs: Optional[Dict] = None
    finish_reason: Optional[Literal["stop", "length"]] = None


class ChatCompletionStreamResponse(BaseModel):
    id: str = Field(default_factory=lambda: f"chatcmpl-{shortuuid.random()}")
    object: str = "chat.completion.chunk"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str
    adapter_name: Optional[str] = None
    choices: List[ChatCompletionResponseStreamChoice]
    usage: Optional[UsageInfo]


class TokenCheckRequestItem(BaseModel):
    model: str
    prompt: str
    max_tokens: int


class TokenCheckRequest(BaseModel):
    prompts: List[TokenCheckRequestItem]


class TokenCheckResponseItem(BaseModel):
    fits: bool
    tokenCount: int
    contextLength: int


class TokenCheckResponse(BaseModel):
    prompts: List[TokenCheckResponseItem]


class EmbeddingsRequest(BaseModel):
    model: Optional[str] = None
    engine: Optional[str] = None
    input: Union[str, List[Any]]
    user: Optional[str] = None


class EmbeddingsResponse(BaseModel):
    object: str = "list"
    data: List[Dict[str, Any]]
    model: str
    usage: UsageInfo


class CompletionRequest(BaseModel):
    model: str
    prompt: Union[str, List[Any]]
    system_ext: Optional[dict] = None
    suffix: Optional[str] = None
    temperature: Optional[float] = 1.0
    repetition_penalty: Optional[float] = None # 1.0
    len_penalty: Optional[float] = None # 0.0
    n: Optional[int] = 1
    min_tokens: Optional[int] = None
    max_tokens: Optional[int] = None
    stop: Optional[Union[str, List[str]]] = None
    stream: Optional[bool] = False
    stream_options: Optional[StreamOptions] = None
    top_p: Optional[float] = 0.7
    echo: Optional[bool] = False
    presence_penalty: Optional[float] = None # 0.0
    frequency_penalty: Optional[float] = None # 0.0
    user: Optional[str] = None
    sticky_session_id: Optional[str] = None
    adapter_name: Optional[str] = None
    logprobs: Optional[int] = None
    ignore_eos: Optional[bool] = False
    seed: Optional[int] = None

class CompletionResponseChoice(BaseModel):
    index: int
    text: str
    logprobs: Optional[Dict[str, Any]] = None
    finish_reason: Optional[Literal["stop", "length"]] = None


class CompletionResponse(BaseModel):
    id: str = Field(default_factory=lambda: f"cmpl-{shortuuid.random()}")
    object: str = "text_completion"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str
    adapter_name: Optional[str] = None
    choices: List[CompletionResponseChoice]
    usage: Optional[UsageInfo]


class CompletionResponseStreamChoice(BaseModel):
    index: int
    text: str
    logprobs: Optional[float] = None
    finish_reason: Optional[Literal["stop", "length"]] = None


class CompletionStreamResponse(BaseModel):
    id: str = Field(default_factory=lambda: f"cmpl-{shortuuid.random()}")
    object: str = "text_completion"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str
    adapter_name: Optional[str] = None
    choices: List[CompletionResponseStreamChoice]
    usage: Optional[UsageInfo]

