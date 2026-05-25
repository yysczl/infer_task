from fastchat.protocol.openai_api_protocol import UsageInfo
from typing import Optional


class UsageInfoExtend(UsageInfo):
    prompt_tokens: int = 0
    total_tokens: int = 0
    completion_tokens: Optional[int] = 0
    batched_cost: float = 0.0
    inital_cost: float = 0.0
    total_cost: float = 0.0
    prompt_throughout: float = 0.0
    completion_throughout: float = 0.0
    total_throughout: float = 0.0
    first_cost: float = 0.0  # initial cost
    cost: float = 0.0  # total cost
