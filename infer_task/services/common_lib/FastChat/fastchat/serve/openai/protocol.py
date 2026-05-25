import logging
import time
from typing import Annotated, Any, ClassVar, Optional, Union, List, Dict
from uuid import uuid4
import importlib
from packaging import version

from fastchat.utils import random_uuid
from fastchat.serve.openai.engine_type import EngineType
from pydantic import (BaseModel, ConfigDict, Field, TypeAdapter,
                      ValidationInfo, field_validator, model_validator)

# Configure logger
logger = logging.getLogger(__name__)


class OpenAIBaseModel(BaseModel):
    # OpenAI API does allow extra fields
    model_config = ConfigDict(extra="allow")

    # Cache class field names
    field_names: ClassVar[Optional[set[str]]] = None

    @model_validator(mode="wrap")
    @classmethod
    def __log_extra_fields__(cls, data, handler):
        result = handler(data)
        if not isinstance(data, dict):
            return result
        field_names = cls.field_names
        if field_names is None:
            # Get all class field names and their potential aliases
            field_names = set()
            for field_name, field in cls.model_fields.items():
                field_names.add(field_name)
                if alias := getattr(field, "alias", None):
                    field_names.add(alias)
            cls.field_names = field_names

        # Compare against both field names and aliases, info level
        if any(k not in field_names for k in data):
            logger.info(
                "The following fields were present in the request " "but ignored: %s",
                data.keys() - field_names,
            )
        return result


class PromptTokenUsageInfo(OpenAIBaseModel):
    cached_tokens: Optional[int] = None


class UsageInfo(OpenAIBaseModel):
    prompt_tokens: int = 0
    total_tokens: int = 0
    completion_tokens: Optional[int] = 0
    prompt_tokens_details: Optional[PromptTokenUsageInfo] = None


class ScoreRequest(BaseModel):
    model: str
    adapter_name: Optional[str] = None
    text_1: Union[List[str], str]
    text_2: Union[List[str], str]
    truncate_prompt_tokens: Optional[Annotated[int, Field(ge=1)]] = None

    # --8<-- [start:score-extra-params]

    mm_processor_kwargs: Optional[dict[str, Any]] = Field(
        default=None,
        description=("Additional kwargs to pass to the HF processor."),
    )

    priority: int = Field(
        default=0,
        description=(
            "The priority of the request (lower means earlier handling; "
            "default: 0). Any priority other than 0 will raise an error "
            "if the served model does not use priority scheduling."),
    )
    # --8<-- [end:score-extra-params]


class ClassificationRequest(BaseModel):
    model: Optional[str] = None
    adapter_name: Optional[str] = None
    input: Union[list[str], str]
    truncate_prompt_tokens: Optional[int] = None
    user: Optional[str] = None

    # --8<-- [start:classification-extra-params]
    priority: int = Field(
        default=0,
        description=(
            "The priority of the request (lower means earlier handling; "
            "default: 0). Any priority other than 0 will raise an error "
            "if the served model does not use priority scheduling."),
    )

    # --8<-- [end:classification-extra-params]

class ScoreResponseData(OpenAIBaseModel):
    index: int
    object: str = "score"
    score: float


class ScoreResponse(OpenAIBaseModel):
    id: str = Field(default_factory=lambda: f"embd-{random_uuid()}")
    object: str = "list"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str
    data: list[ScoreResponseData]
    usage: UsageInfo

class ClassificationData(OpenAIBaseModel):
    index: int
    label: Optional[str]
    probs: list[float]
    num_classes: int


class ClassificationResponse(OpenAIBaseModel):
    id: str = Field(default_factory=lambda: f"classify-{random_uuid()}")
    object: str = "list"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str
    data: list[ClassificationData]
    usage: UsageInfo


class KeywordsRequest(BaseModel):
    model: Optional[str] = None
    adapter_name: Optional[str] = None
    prompt: str

class KeywordsResponse(OpenAIBaseModel):
    id: str = Field(default_factory=lambda: f"keywords-{random_uuid()}")
    object: str = "keywords.completion"
    created: Optional[int] = Field(default_factory=lambda: int(time.time()))
    model: Optional[str] = None
    keywords: Optional[List[str]] = None

class ChatClassificationRequest(OpenAIBaseModel):
    model: Optional[str] = None
    adapter_name: Optional[str] = None
    system_ext: Optional[Dict] = None
    messages: Union[str, List[Dict[str, Any]]]

    @staticmethod
    def to_engine_classification_request(
        engine_type: EngineType,
        model: str,
        prompt: Union[str, List[str]],
        request: "ChatClassificationRequest",
    ) -> "ClassificationRequest":
        if engine_type == EngineType.VLLM:
            if version.parse(importlib.metadata.version("vllm")) >= version.parse("v0.14.0"):
                from vllm.entrypoints.pooling.classify.protocol import ClassificationCompletionRequest as VllmClassificationRequest
            else:
                from vllm.entrypoints.openai.protocol import ClassificationRequest as VllmClassificationRequest
            return VllmClassificationRequest(
                model=model if model else request.model,
                adapter_name=request.adapter_name,
                input=prompt,
            )
        else:
            raise ValueError(f"Unsupported engine type: {engine_type}")

class ChatClassificationResponse(OpenAIBaseModel):
    id: str = Field(default_factory=lambda: f"chat-classify-{random_uuid()}")
    object: str = "list"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str
    data: list[ClassificationData]
    usage: UsageInfo

    @staticmethod
    def from_engine_classification_response(
        engine_type: EngineType,
        model: str,
        classification_response: "ClassificationResponse",
    ) -> "ChatClassificationResponse":
        if engine_type == EngineType.VLLM:
            return ChatClassificationResponse(
                model= model if model else classification_response.model,
                data=[ClassificationData(index=data.index,
                        label=data.label,
                        probs=data.probs,
                        num_classes=data.num_classes) for data in classification_response.data
                    ],
                usage=UsageInfo(
                    prompt_tokens=classification_response.usage.prompt_tokens,
                    total_tokens=classification_response.usage.total_tokens,
                    completion_tokens=classification_response.usage.completion_tokens,
                    prompt_tokens_details=classification_response.usage.prompt_tokens_details,
                ),
            )
        else:
            raise ValueError(f"Unsupported engine type: {engine_type}")