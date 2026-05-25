"""A server that provides OpenAI-compatible RESTful APIs. It supports:

- Chat Completions. (Reference: https://platform.openai.com/docs/api-reference/chat)
- Completions. (Reference: https://platform.openai.com/docs/api-reference/completions)
- Embeddings. (Reference: https://platform.openai.com/docs/api-reference/embeddings)

"""
import argparse
import asyncio
import base64
import hashlib
import json
import logging
import random
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import (Annotated, Any, AsyncGenerator, Dict, Generator, List,
                    Optional, Union)

import aiohttp
import fastapi
import httpx
import redis.asyncio as redis
import shortuuid
import tiktoken
import typing_extensions
import uvicorn
from fastapi import Depends, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (JSONResponse, PlainTextResponse,
                               StreamingResponse)
from fastapi.security.http import HTTPAuthorizationCredentials, HTTPBearer
from fastchat.custom_decorator import api_completions_exception_handler, api_stream_generator_exception_handler
from fastchat.constants import (WORKER_API_EMBEDDING_BATCH_SIZE,
                                WORKER_API_TIMEOUT, WORKER_TINY_API_TIMEOUT,
                                ErrorCode)
from fastchat.conversation import Conversation, SeparatorStyle
from fastchat.protocol.openai_api_protocol import (
    ChatCompletionRequest, ChatCompletionResponse,
    ChatCompletionResponseChoice, ChatCompletionResponseStreamChoice,
    ChatCompletionStreamResponse, ChatMessage, CompletionRequest,
    CompletionResponse, CompletionResponseChoice,
    CompletionResponseStreamChoice, CompletionStreamResponse, DeltaMessage,
    EmbeddingsRequest, EmbeddingsResponse, ErrorResponse, ModelCard, ModelList,
    ModelPermission, StreamOptions)
from fastchat.utils import is_valid_http_url
from fastchat.serve.openai.protocol import (
    ScoreRequest, UsageInfo, ClassificationRequest, ClassificationResponse,
    KeywordsRequest, KeywordsResponse, ChatClassificationRequest, ChatClassificationResponse)
from fastchat.serve.app import (HTTPX_DEFAULT_LIMITS,
                                HTTPX_DEFAULT_TIMEOUT_CONFIG)
from fastchat.serve.metrics import Stats, infer_api_metrics
from fastchat.constants import X_SERVED_MODEL_HEADER_NAME
from prometheus_client.exposition import generate_latest
from pydantic import BaseModel
from pydantic_settings import BaseSettings

from pylib.fastapi import (AsyncClientWithRequestId, get_is_stress, get_log_id,
                           get_request_id, get_stress_flag, get_trace_code,
                           get_uber_trace_id)
from pylib.zlog.logger import LOGGING_CONFIG

logger = logging.getLogger(__name__)

conv_template_map = {}
model_details_map = {}
tokenizer_map = {}


fetch_timeout = aiohttp.ClientTimeout(total=WORKER_TINY_API_TIMEOUT)
async def fetch_remote(
        url, pload=None, name=None, headers=None, request_fetch_timeout=None):
    try:
        request_headers = {
            "User-Agent": "OpenAI API Server",
            "x-request-id": get_request_id(),
            "x_bd_logid": get_log_id(),
            "tracecode": get_trace_code(),
            "Uber-Trace-Id": get_uber_trace_id()
        }
        if get_stress_flag():
            request_headers["X-Zyb-Ctx-Stress-Flag"] = get_stress_flag()
        if headers:
            request_headers.update(headers)
        async with aiohttp.ClientSession(
                timeout=fetch_timeout if request_fetch_timeout is None else request_fetch_timeout,
                headers=request_headers,
                connector=get_tcp_connector(),
                connector_owner=False,
        ) as session:
            async with session.post(url, json=pload) as response:
                chunks = []
                if response.status != 200:
                    err_info = json.dumps({
                        "text": f"{response}",
                        "x-request-id": request_headers["x-request-id"],
                        "x_bd_logid": request_headers["x_bd_logid"],
                        "tracecode": request_headers["tracecode"],
                        "Uber-Trace-Id": request_headers["Uber-Trace-Id"]
                    })
                    logging.error(f"Fetch info from worker failed: {err_info}")
                    raise ValueError(f"Fetch info from worker failed: {response}")
                async for chunk, _ in response.content.iter_chunks():
                    chunks.append(chunk)
            output = b"".join(chunks)
        if name is not None:
            res = json.loads(output)
            if name != "":
                res = res[name]
            return res
        return output

    except Exception as e:
        err_info = json.dumps({
            "text": f"An unexpected error occurred: {str(e)}",
            "error_code": ErrorCode.INTERNAL_ERROR,
            "x-request-id": request_headers["x-request-id"],
            "x_bd_logid": request_headers["x_bd_logid"],
            "tracecode": request_headers["tracecode"],
            "Uber-Trace-Id": request_headers["Uber-Trace-Id"]
        })
        logging.error(f"Fetch info from worker failed: {err_info}")
        raise ValueError(f"Fetch info from worker failed: {str(e)}")

# 限流器配置
class RatelimiterConfig(BaseModel):
    throughput_threshold: Optional[float] = -1 # tokens/sec, -1表示未配置，0表示不限制速率，>0 表示限制速率
    calc_average: Optional[bool] = True
    max_items: Optional[int] = None
    ttl: Optional[int] = None

class AppSettings(BaseSettings):
    # The address of the model controller.
    controller_address: str = "http://localhost:21001"
    api_keys: Optional[List[str]] = None
    worker_address: str = ""
    worker_address_by_group: Optional[dict] = None
    worker_address_by_group_pct: Optional[dict] = None
    route_stricky_session: bool = False
    route_stricky_session_grey_pct_by_group: Optional[dict] = None # {"a": 10.0, "b": 20.0}
    forward_request_model_group: Optional[List[str]] = None # ["zlm-chat-v1.2.2-fp8"]
    model_name: Optional[str] = None
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_pwd: Optional[str] = None
    redis_command_timeout: float = 0.3
    redis_socket_timeout: float = 0.5
    redis_socket_connect_timeout: float = 0.5
    redis_pool_max_connections: int = 200 # 连接池默认最大支持连接数
    redis_pool_health_check_interval: int = 0 # 连接池健康检查间隔，0表示不检查
    redis_key_prefix_ratelimit_worker_throughput: Optional[str] = None
    redis_key_ttl_ratelimit_worker_throughput: int = 5 # second
    http_client_connections_limit: int = 1000 # 实际每个pod连接数还需要乘以进程数量，线上默认为4（当前线上每个pod可用端口数约2w个）
    http_client_keepalive_timeout: int = 15
    http_client_ttl_dns_cache: int = 3 # 3s后清除DNS缓存
    worker_completion_throughput_threshold: float = 0 # tokens/sec
    calc_worker_completion_throughput_in_average: bool = False # is calc completion throughput in avg or not
    calc_worker_completion_throughput_max_items: int = 10 # max items used to calc completion throughput in avg
    ratelimiter_config_by_worker_group: Optional[dict[str, RatelimiterConfig]] = None # {"zroleplay-summary": {"calc_average": True, "max_items": 10, "ttl": 60}}

app_settings = AppSettings()

# 延迟初始化，避免在模块导入时创建（此时没有事件循环）
tcp_connector = None

def get_tcp_connector() -> aiohttp.TCPConnector:
    """获取或创建全局 TCP connector（延迟初始化）"""
    global tcp_connector
    if tcp_connector is None:
        tcp_connector = aiohttp.TCPConnector(
            limit=app_settings.http_client_connections_limit,
            keepalive_timeout=app_settings.http_client_keepalive_timeout,
            ttl_dns_cache=app_settings.http_client_ttl_dns_cache,
        )
        logger.info(f"TCP connector created, limit: {app_settings.http_client_connections_limit}, keepalive_timeout: {app_settings.http_client_keepalive_timeout}, ttl_dns_cache: {app_settings.http_client_ttl_dns_cache}")

    logger.info(f"TCP connector currently open connections: hosts={len(tcp_connector._conns)}, "
                f"total_connections={sum(len(conns) for conns in tcp_connector._conns.values())}, "
                f"limit: {tcp_connector.limit}, limit_per_host: {tcp_connector.limit_per_host}")
    return tcp_connector

@asynccontextmanager
async def lifespan(app: fastapi.FastAPI):
    """管理应用生命周期：启动和关闭时的资源管理"""
    # Startup: 应用启动时执行（目前无需特殊操作）
    yield
    # Shutdown: 应用关闭时执行
    global tcp_connector
    if tcp_connector is not None:
        await tcp_connector.close()
        logger.info("TCP connector closed")

app = fastapi.FastAPI(lifespan=lifespan)
request_headers_default = {"User-Agent": "OpenAI API Server"}
get_bearer_token = HTTPBearer(auto_error=False)

@app.get("/metrics")
@app.get("/runtime-metrics")
async def api_metrics(request: Request):
    return PlainTextResponse(generate_latest(registry=infer_api_metrics.registry))

async def check_api_key(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(get_bearer_token),
) -> str:
    if app_settings.api_keys:
        if auth is None or (token := auth.credentials) not in app_settings.api_keys:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": {
                        "message": "",
                        "type": "invalid_request_error",
                        "param": None,
                        "code": "invalid_api_key",
                    }
                },
            )
        return token
    else:
        # api_keys not set; allow all
        return None


def create_error_response(code: int, message: str, status_code=400) -> JSONResponse:
    infer_api_metrics.log_error_request({"is_stress": get_is_stress(), "status_code": code})
    return JSONResponse(
        ErrorResponse(message=message, code=code).model_dump(), status_code=status_code
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    return create_error_response(ErrorCode.VALIDATION_TYPE_ERROR, str(exc))


async def check_model(request) -> Optional[JSONResponse]:
    ret = None
    if app_settings.worker_address:
        # TODO check model on models
        return ret
    else:
        controller_address = app_settings.controller_address
        async with AsyncClientWithRequestId() as client:
            models_ret = await client.post(controller_address + "/list_models")
            models = models_ret.json()["models"]
    model_name = request.model.split('/')[0]
    if model_name not in models:
        ret = create_error_response(
            ErrorCode.INVALID_MODEL,
            f"Only {'&&'.join(models)} allowed now, your model {request.model}",
        )
    return ret


async def check_length(
    request, prompt, max_tokens, worker_addr,
):
    if prompt is None:
        return None
    model_name = request.model.split('/')[0]
    context_len = model_details_map.get((worker_addr, model_name))
    if context_len is None:
        context_len = await fetch_remote(
            worker_addr + "/model_details",
            {},
            "context_length"
        )
        logging.info(f"api cached: /model_details, context_len: {context_len}")
        assert(type(context_len) is int and context_len > 0)
        model_details_map[(worker_addr, model_name)] = context_len

    token_num = await fetch_remote(
        worker_addr + "/count_token",
        {"prompt": prompt},
        "count"
    )

    if token_num + max_tokens > context_len:
        return create_error_response(
            ErrorCode.CONTEXT_OVERFLOW,
            f"This model's maximum context length is {context_len} tokens. "
            f"However, you requested {max_tokens + token_num} tokens "
            f"({token_num} in the messages, "
            f"{max_tokens} in the completion). "
            f"Please reduce the length of the messages or completion.",
        )
    else:
        return None


def check_requests(request) -> Optional[JSONResponse]:
    # Check all params
    if request.max_tokens is not None and request.max_tokens <= 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.max_tokens} is less than the minimum of 1 - 'max_tokens'",
        )
    if request.min_tokens is not None and request.min_tokens < 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.min_tokens} is less than the minimum of 0 - 'min_tokens'",
        )
    if request.min_tokens is not None and request.min_tokens > request.max_tokens:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.min_tokens} is greater than {request.max_tokens} - 'min_tokens'",
        )
    if request.n is not None and request.n <= 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.n} is less than the minimum of 1 - 'n'",
        )
    if request.temperature is not None and request.temperature < 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.temperature} is less than the minimum of 0 - 'temperature'",
        )
    if request.temperature is not None and request.temperature > 2:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.temperature} is greater than the maximum of 2 - 'temperature'",
        )
    if request.top_p is not None and request.top_p < 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.top_p} is less than the minimum of 0 - 'top_p'",
        )
    if request.top_p is not None and request.top_p > 1:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.top_p} is greater than the maximum of 1 - 'temperature'",
        )
    if request.stop is not None and (
        not isinstance(request.stop, str) and not isinstance(request.stop, list)
    ):
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.stop} is not valid under any of the given schemas - 'stop'",
        )

    return None


def process_input(model_name, inp):
    if isinstance(inp, str):
        inp = [inp]
    elif isinstance(inp, list):
        if isinstance(inp[0], int):
            decoding = tiktoken.model.encoding_for_model(model_name)
            inp = [decoding.decode(inp)]
        elif isinstance(inp[0], list):
            decoding = tiktoken.model.encoding_for_model(model_name)
            inp = [decoding.decode(text) for text in inp]

    return inp


async def get_gen_params(
    model_name: str,
    worker_addr: str,
    messages: Union[str, List[Dict[str, str]]],
    *,
    temperature: float,
    top_p: float,
    min_tokens: Optional[int],
    max_tokens: Optional[int],
    echo: Optional[bool],
    logprobs: Optional[Union[bool, int]],
    stream: Optional[bool],
    stop: Optional[Union[str, List[str]]],
    repetition_penalty: float,
    len_penalty: float,
    presence_penalty: Optional[float],
    frequency_penalty: Optional[float],
    adapter_name: Optional[str],
    enable_thinking: Optional[bool] = False,
    thinking_budget: Optional[int] = 0,
    system_ext: Optional[dict] = None,
    top_logprobs: Optional[int] = None,
    ignore_eos: Optional[bool] = None,
) -> Dict[str, Any]:
    conv = await get_conv(model_name, worker_addr)
    conv = Conversation(
        name=conv["name"],
        system_template=conv["system_template"],
        system_message=conv["system_message"],
        roles=conv["roles"],
        messages=list(conv["messages"]),  # prevent in-place modification
        offset=conv["offset"],
        sep_style=SeparatorStyle(conv["sep_style"]),
        sep=conv["sep"],
        sep2=conv["sep2"],
        stop_str=conv["stop_str"],
        stop_token_ids=conv["stop_token_ids"],
    )

    prompt = None
    if isinstance(messages, str):
        prompt = messages
    elif system_ext is None:
        for message in messages:
            msg_role = message["role"]
            if msg_role == "system":
                conv.set_system_message(message["content"])
            elif msg_role == "user":
                conv.append_message(conv.roles[0], message["content"])
            elif msg_role == "assistant":
                conv.append_message(conv.roles[1], message["content"])
            else:
                raise ValueError(f"Unknown role: {msg_role}")
        # Add a blank message for the assistant.
        conv.append_message(conv.roles[1], None)
        prompt = conv.get_prompt()
    else:
        # message is not str (not text request), system_ext is not None,
        # so use prompt builder.
        system_ext["messages"] = messages


    if max_tokens is None:
        max_tokens = 512
    gen_params = {
        "random_seed": random.randint(0, 1000),
        "model": model_name,
        "prompt": prompt,
        "messages": messages, # 始终透传 messages
        "system_ext": system_ext,
        "temperature": temperature,
        "top_p": top_p,
        "max_new_tokens": max_tokens,
        "echo": echo,
        "logprobs": logprobs,
        "stream": stream,
        "repetition_penalty": repetition_penalty,
        "len_penalty": len_penalty,
        "presence_penalty": presence_penalty,
        "frequency_penalty": frequency_penalty,
        "adapter_name": adapter_name,
        "enable_thinking": enable_thinking,
        "thinking_budget" : thinking_budget,
        "top_logprobs": top_logprobs,
        "ignore_eos": ignore_eos,
    }

    if min_tokens is not None:
        gen_params["min_tokens"] = min_tokens

    if not stop:
        gen_params.update(
            {"stop": conv.stop_str, "stop_token_ids": conv.stop_token_ids}
        )
    else:
        gen_params.update({"stop": stop})

    # TODO API call refactor
    gen_params["repetition_penalty"] = None
    gen_params["len_penalty"] = None
    gen_params["presence_penalty"] = None
    gen_params["frequency_penalty"] = None

    model_name = model_name.split('/')[0]
    model_name = model_name.lower()
    if model_name.startswith("zroleplay"):
        if gen_params["repetition_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["repetition_penalty"] = 1.0
        if gen_params["len_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["len_penalty"] = 1.0
        if gen_params["presence_penalty"] is None:
            gen_params["presence_penalty"] = 1.2
        if gen_params["frequency_penalty"] is None:
            gen_params["frequency_penalty"] = 1.2
    elif model_name == "zlm" or model_name.startswith("zlm"):
        if gen_params["repetition_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["repetition_penalty"] = 1.0
        if gen_params["len_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["len_penalty"] = 1.0
        if gen_params["presence_penalty"] is None:
            gen_params["presence_penalty"] = 0
        if gen_params["frequency_penalty"] is None:
            gen_params["frequency_penalty"] = 0
    elif model_name.startswith("aizuowen-strategy"):
        if gen_params["repetition_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["repetition_penalty"] = 1.0
        if gen_params["len_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["len_penalty"] = 1.0
        if gen_params["presence_penalty"] is None:
            gen_params["presence_penalty"] = 0
        if gen_params["frequency_penalty"] is None:
            gen_params["frequency_penalty"] = 0
    elif model_name.startswith("strategy-"): # strategy-azw和strategy-gkai
        if gen_params["repetition_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["repetition_penalty"] = 1.0
        if gen_params["len_penalty"] is None: # len_penalty暂时未在worker中使用
            gen_params["len_penalty"] = 1.0
        if gen_params["presence_penalty"] is None:
            gen_params["presence_penalty"] = 0
        if gen_params["frequency_penalty"] is None:
            gen_params["frequency_penalty"] = 0
    elif model_name.startswith("crushie"):
        if gen_params["repetition_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["repetition_penalty"] = 1.0
        if gen_params["len_penalty"] is None: # len_penalty暂时未在worker中使用
            gen_params["len_penalty"] = 1.0
        if gen_params["presence_penalty"] is None:
            gen_params["presence_penalty"] = 0.1
        if gen_params["frequency_penalty"] is None:
            gen_params["frequency_penalty"] = 0.1
    elif model_name.startswith("pooca"):
        if gen_params["repetition_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["repetition_penalty"] = 1.0
        if gen_params["len_penalty"] is None: # len_penalty暂时未在worker中使用
            gen_params["len_penalty"] = 1.0
        if gen_params["presence_penalty"] is None:
            gen_params["presence_penalty"] = 0
        if gen_params["frequency_penalty"] is None:
            gen_params["frequency_penalty"] = 0
    else:
        logger.error(f"FIXME: default parameter values, model_name: {model_name}")

    logger.info(f"get_gen_params result - conv: {conv.name}, params: {gen_params}")

    return gen_params


import functools
import time
from typing import Any, Callable, Dict

from pylib.utils.consistent_hash_router import ConsistentHashRouter


# 添加性能监控装饰器
def performance_monitor(func: Callable) -> Callable:
    """
    性能监控装饰器，用于记录函数调用时间
    """
    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        start_time = time.time()
        result = await func(*args, **kwargs)
        elapsed_time = (time.time() - start_time) * 1000  # 转换为毫秒

        # 记录执行时间超过阈值的调用
        if elapsed_time > 50:  # 50毫秒阈值
            logger.warning(f"性能警告: {func.__name__} 执行时间: {elapsed_time:.2f}ms")

        return result
    return wrapper

@performance_monitor
async def get_worker_address_consistent_hash(model_name: str, worker_group: str = None, session_id: str = None) -> str:
    """
    使用一致性哈希算法选择worker地址，确保相同的session_id总是路由到相同的worker

    :param model_name: worker的模型名称
    :param session_id: 会话ID，用于一致性哈希
    :param worker_group: 可选的 worker 组用于路由
    :return: worker地址
    :raises: :class:`ValueError`: 请求的模型没有可用的 worker 或 session_id 无效
    """
    worker_addr = None

    # 增强异常处理：检查session_id是否有效
    if not session_id or session_id.strip() == "":
        raise ValueError("Valid session_id parameter is required")

    # 检查model_name是否有效
    if not model_name or model_name.strip() == "":
        raise ValueError("Valid model_name parameter is required")

    if not app_settings.worker_address or app_settings.worker_address == "":
        raise ValueError(f"No default worker configured: model_name: {model_name}, worker_group: {worker_group}, session_id: {session_id}")

    try:
        # 基于worker组和百分比的选择
        if worker_group and app_settings.worker_address_by_group_pct:
            group_value = app_settings.worker_address_by_group_pct.get(worker_group, None)
            if not group_value:
                logger.warning(f"route_stricky_session - Worker group not found, using default worker_address, group: {worker_group}, session_id: {session_id}")
            else:
                # 使用一致性哈希算法确保分布符合百分比要求
                worker_addr, interval = ConsistentHashRouter.select_by_percentage(
                    session_id, group_value, use_fast_hash=False
                )
                if worker_addr:
                    # 使用公共方法计算日志中的哈希值
                    hash_value = ConsistentHashRouter.calculate_hash(session_id, use_fast_hash=True)
                    logger.info(f"route_stricky_session - Consistent hash selected worker: session_id={session_id}, "
                                f"hash={hash_value}, "
                                f"interval=[{interval['start']}-{interval['end']}], "
                                f"percentage={interval['pct']}%, worker={worker_addr}")

        # 基于worker组的直接映射
        elif worker_group and app_settings.worker_address_by_group:
            worker_addr = app_settings.worker_address_by_group.get(worker_group, None)
            if worker_addr:
                logger.info(f"route_stricky_session - Selected worker based on worker_group: session_id={session_id}, "
                            f"group={worker_group}, worker={worker_addr}")
            else:
                logger.warning(f"route_stricky_session - Worker group not found in worker_address_by_group, group: {worker_group}, session_id: {session_id}")

        # 如果上述方法未能选择worker，使用默认worker
        if not worker_addr:
            if not app_settings.worker_address:  # Check for empty list
                raise ValueError(f"No available workers for model {model_name} (empty list), session_id: {session_id}")

            # 如果有多个默认worker，使用session_id确定性地选择一个
            if isinstance(app_settings.worker_address, list):
                workers = app_settings.worker_address
                worker_addr, index = ConsistentHashRouter.select_from_list(
                    session_id, workers, use_fast_hash=True
                )
                logger.info(f"route_stricky_session - Selected from default worker list: session_id={session_id}, "
                            f"index={index}/{len(workers)}, worker={worker_addr}")
            else:
                worker_addr = app_settings.worker_address
                logger.info(f"route_stricky_session - Using default worker: session_id={session_id}, worker={worker_addr}")

    except Exception as e:
        if not isinstance(e, ValueError):
            logger.error(f"route_stricky_session - Exception occurred while selecting worker: {str(e)}")
            raise ValueError(f"Exception occurred while selecting worker: {str(e)}")
        raise

    # 没有可用的worker
    if not worker_addr:
        raise ValueError(f"route_stricky_session - No available worker for model {model_name}, group: {worker_group}, session_id: {session_id}")

    logger.debug(f"route_stricky_session - model_name: {model_name}, group: {worker_group}, worker_addr: {worker_addr}, session_id: {session_id}")
    return worker_addr


async def get_worker_address(model_name: str, worker_group: str = None, sticky_session_id: str = None, http_request: Request = None) -> str:
    """
    Get worker address based on the requested model

    :param model_name: The worker's model name
    :return: Worker address from the controller
    :raises: :class:`ValueError`: No available worker for requested model
    """
    worker_addr = None
    logger.info(f"get_worker_address: model_name={model_name}, worker_group={worker_group}, sticky_session_id={sticky_session_id}, app_settings.route_stricky_session={app_settings.route_stricky_session}, app_settings.route_stricky_session_grey_pct_by_group={app_settings.route_stricky_session_grey_pct_by_group}")

    # 获取强制指定 worker 地址
    if http_request:
        if (worker_addr := http_request.headers.get("llm-worker-addr", None)) is not None and is_valid_http_url(worker_addr):
            logger.info(f"get_worker_address use force_worker_url: {worker_addr}")
            return worker_addr

    # 常规配置获取address
    if app_settings.route_stricky_session:
        # 确保 sticky_session_id 存在，否则无法使用一致性哈希路由
        if not sticky_session_id:
            logger.info(f"route_stricky_session - sticky_session_id is empty, skipping consistent hash routing")
        else:
            grey_pct = 0.0
            # TODO 对所有组走新的逻辑
            if app_settings.route_stricky_session_grey_pct_by_group and (worker_group and worker_group in app_settings.route_stricky_session_grey_pct_by_group):
                try:
                    # 获取当前 group 配置的灰度百分比（支持小数）
                    grey_pct = float(app_settings.route_stricky_session_grey_pct_by_group.get(worker_group, 0))
                    # 处理边界值
                    if grey_pct <= 0:
                        # 百分比为 0 或负数，不进行灰度
                        logger.info(f"route_stricky_session - grey pct <= 0, skipping: model={model_name}, group={worker_group}, pct={grey_pct}")
                    elif grey_pct >= 100:
                        # 百分比为 100 或更大，全量灰度
                        logger.info(f"route_stricky_session - grey pct >= 100, using consistent hash for all: model={model_name}, group={worker_group}, pct={grey_pct}")
                        return await get_worker_address_consistent_hash(model_name, worker_group, sticky_session_id)
                    else:
                        # 使用随机数 0-10000 来支持小数百分比（精确到 0.01%）
                        random_value = random.randint(1, 10000) / 100.0
                        if random_value <= grey_pct:
                            logger.info(f"route_stricky_session - grey routing hit: model={model_name}, group={worker_group}, pct={grey_pct}, random={random_value}")
                            return await get_worker_address_consistent_hash(model_name, worker_group, sticky_session_id)
                        else:
                            logger.info(f"route_stricky_session - grey routing miss: model={model_name}, group={worker_group}, pct={grey_pct}, random={random_value}")
                except Exception as e:
                    logger.error(f"route_stricky_session - grey routing exception: model={model_name}, group={worker_group}, error={str(e)}")

    if app_settings.worker_address:
        # 优先带pct的worker group
        if worker_group and app_settings.worker_address_by_group_pct:
            group_value = app_settings.worker_address_by_group_pct.get(worker_group, None)
            if not group_value:
                worker_addr =  app_settings.worker_address
                logger.warning(f"worker group not found, use worker_address, group: {worker_group}, address: {worker_addr}")
            else:
                cumulative_percent = 0
                # 使用随机数 0-10000 来支持小数百分比（精确到 0.01%）
                random_percent = random.randint(1, 10000) / 100.0
                for group in group_value:
                    cumulative_percent += group["pct"]
                    target_worker_address = group["worker"]
                    if random_percent <= cumulative_percent:
                        worker_addr = target_worker_address
                        logger.info(f"worker_address_by_group_pct, random_percent: {random_percent}, cumulative_percent: {cumulative_percent}, address: {worker_addr}")
                        break
                logger.info(f"worker_address_by_group_pct, worker_group: {worker_group}, address: {worker_addr}")

        elif worker_group and app_settings.worker_address_by_group:
            worker_addr = app_settings.worker_address_by_group.get(worker_group, None)
            logger.info(f"worker_address_by_group, worker_group: {worker_group}, address: {worker_addr}")
            if not worker_addr:
                worker_addr =  app_settings.worker_address
                logger.warning(f"worker group not found, use worker_address, group: {worker_group}, address: {worker_addr}")

        # 否则是用默认 worker_address
        if not worker_addr:
            worker_addr =  app_settings.worker_address
    else:
        controller_address = app_settings.controller_address
        worker_addr = await fetch_remote(
            controller_address + "/get_worker_address",
            {"model": model_name},
            "address"
        )

    # No available worker
    if not worker_addr:
        raise ValueError(f"No available worker for {model_name}")

    logger.debug(f"model_name: {model_name}, worker_addr: {worker_addr}")
    return worker_addr


async def get_conv(model_name: str, worker_addr: str):
    model_name = model_name.split('/')[0]
    conv_template = conv_template_map.get((worker_addr, model_name))
    if conv_template is None:
        conv_template = await fetch_remote(
            worker_addr + "/worker_get_conv_template",
            {"model": model_name},
            "conv"
        )
        conv_template_map[(worker_addr, model_name)] = conv_template

        logging.info(f"api cached: /worker_get_conv_template, conv_template: {conv_template}")
        assert (conv_template is not None and type(conv_template) is dict)
        conv_template_map[(worker_addr, model_name)] = conv_template

    return conv_template

_redis_pool: Optional[redis.ConnectionPool] = None

def get_redis_pool() -> redis.ConnectionPool:
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = redis.ConnectionPool(
            host=app_settings.redis_host,
            port=app_settings.redis_port,
            db=app_settings.redis_db,
            password=app_settings.redis_pwd,
            socket_timeout=app_settings.redis_socket_timeout,
            socket_connect_timeout=app_settings.redis_socket_connect_timeout,
            max_connections=app_settings.redis_pool_max_connections,
            health_check_interval=app_settings.redis_pool_health_check_interval,
        )
    return _redis_pool

def get_redis_conn() -> redis.Redis:
    return redis.Redis.from_pool(get_redis_pool())

def get_redis_key_worker_completion_throughput(worker_addr:str):
    if not app_settings.redis_key_prefix_ratelimit_worker_throughput:
        raise ValueError(f"redis_key_prefix_ratelimit_worker_throughput value is empty, worker: {worker_addr}")
    worker_addr_md5 = hashlib.md5(worker_addr.encode()).hexdigest()
    return f"{app_settings.redis_key_prefix_ratelimit_worker_throughput}:worker_{worker_addr_md5}"


def get_redis_key_worker_completion_throughput_list(worker_addr:str):
    value_key = get_redis_key_worker_completion_throughput(worker_addr)
    return f"{value_key}:list"


async def calc_avg_completion_throughput(
    is_calc_average: bool,
    redis_conn: redis.Redis,
    list_key: str,
    completion_throughput: float,
    list_key_ttl: int,
    list_max_items: int,
) -> float:
    """
    Calculate the average completion throughput

    :param is_calc_average: Whether to calculate the average completion throughput
    :param redis_conn: Redis connection
    :param list_key: List key to store the completion throughput values
    :param completion_throughput: Completion throughput value to be added to the list
    :param list_key_ttl: List key TTL to store the completion throughput values
    :param list_max_items: List max items to store the completion throughput values
    :return: Average completion throughput
    """
    if not is_calc_average:
        return completion_throughput

    lua_script_get_avg_list = """
local key = KEYS[1]
local max_length = tonumber(ARGV[1])
local value = tonumber(ARGV[2])
local ttl = tonumber(ARGV[3])

redis.call('LPUSH', key, value)
redis.call('LTRIM', key, 0, max_length - 1)
redis.call('EXPIRE', key, ttl)

local item_list = redis.call('LRANGE', key, 0, -1)

local sum = 0
for _,v in pairs(item_list) do -- Get the sum of all value in item_list
    sum = sum + v
end

local avg = sum / #item_list

return tostring(avg);
"""
    average = await redis_conn.eval(lua_script_get_avg_list, 1, list_key, list_max_items, completion_throughput, list_key_ttl)
    return round(float(average), 2)


async def set_worker_completion_throughput(
    worker_group: str, worker_addr: str, completion_throughput: float
):
    # 全局限流策略配置
    ratelimit_key_ttl = app_settings.redis_key_ttl_ratelimit_worker_throughput
    if ratelimit_key_ttl is None or not isinstance(ratelimit_key_ttl, int):
        logging.error(f"invalid value: redis_key_ttl_ratelimit_worker_throughput, {ratelimit_key_ttl}")
        return
    # calculates completion_throughput in average if configured, or same value used
    list_key = get_redis_key_worker_completion_throughput_list(worker_addr)
    is_calc_average = app_settings.calc_worker_completion_throughput_in_average
    if is_calc_average is None or not isinstance(is_calc_average, bool):
        logging.error(f"invalid value: calc_worker_completion_throughput_in_average, {is_calc_average}")
        return
    list_max_items = app_settings.calc_worker_completion_throughput_max_items
    if list_max_items is None or not isinstance(list_max_items, int):
        logging.error(f"invalid value: calc_worker_completion_throughput_max_items, {list_max_items}")
        return
    list_key_ttl = ratelimit_key_ttl * 5

    # 组维度限流策略配置
    if app_settings.ratelimiter_config_by_worker_group is not None and isinstance(app_settings.ratelimiter_config_by_worker_group, dict):
        ratelimiter_config = app_settings.ratelimiter_config_by_worker_group.get(worker_group, None)
        if ratelimiter_config is not None and isinstance(ratelimiter_config, RatelimiterConfig):
            if ratelimiter_config.calc_average is not None:
                is_calc_average = ratelimiter_config.calc_average
            if ratelimiter_config.max_items is not None:
                list_max_items = ratelimiter_config.max_items
            if ratelimiter_config.ttl is not None:
                list_key_ttl = ratelimiter_config.ttl * 5

    start_time = time.time()
    try:
        if completion_throughput is None or completion_throughput <= 0:
            raise ValueError(f"invalid completion_throughput value: {completion_throughput}")

        completion_throughput = round(completion_throughput, 2)

        completion_throughput_avg = await asyncio.wait_for(
            calc_avg_completion_throughput(
                is_calc_average=is_calc_average,
                redis_conn=get_redis_conn(),
                list_key=list_key,
                completion_throughput=completion_throughput,
                list_max_items=list_max_items,
                list_key_ttl=list_key_ttl,
            ),
            timeout=app_settings.redis_command_timeout,
        )

        if completion_throughput_avg is None or completion_throughput_avg <= 0:
            raise ValueError(f"invalid avg completion_throughput value: {completion_throughput_avg}, origin: {completion_throughput}")

        await asyncio.wait_for(
            get_redis_conn().setex(
                name=get_redis_key_worker_completion_throughput(worker_addr),
                value=completion_throughput_avg,
                time=ratelimit_key_ttl,
            ),
            timeout=app_settings.redis_command_timeout,
        )
        logging.info(
            f"set_worker_completion_throughput, worker_group: {worker_group}, worker_addr: {worker_addr}, value: {completion_throughput}, avg_value: {completion_throughput_avg}, time cost: {1000*(time.time() - start_time):.3f}ms, "
            f"redis list(max_items, ttl, key): ({list_max_items}, {list_key_ttl}, {list_key})"
        )
    except Exception as exc:
        logging.error(
            f"set_worker_completion_throughput error, worker_group: {worker_group}, worker_addr: {worker_addr}, value: {completion_throughput}, error: {repr(exc)}, message: {str(exc)}",
            exc_info=exc
        )
    # finally:
    #     try:
    #         if redis_conn is not None:
    #             await asyncio.wait_for(
    #                 redis_conn.aclose(), timeout=app_settings.redis_command_timeout
    #             )
    #     except Exception as exc:
    #         logging.error(
    #             f"set_worker_completion_throughput error in finally, worker_addr: {worker_addr}, value: {completion_throughput}, error: {repr(exc)}, message: {str(exc)}",
    #             exc_info=exc
    #         )

async def get_worker_completion_throughput(worker_group: str, worker_addr: str):
    completion_throughput = None
    start_time = time.time()
    try:
        completion_throughput = await asyncio.wait_for(
            get_redis_conn().get(
                name=get_redis_key_worker_completion_throughput(worker_addr)
            ),
            timeout=app_settings.redis_command_timeout,
        )
        logging.info(f"get_worker_completion_throughput, worker_group: {worker_group}, worker_addr: {worker_addr}, value: {completion_throughput}, time cost: {1000*(time.time() - start_time):.3f}ms")
        if completion_throughput is not None:
            completion_throughput = float(completion_throughput)

    except Exception as exc:
        logging.error(
            f"get_worker_completion_throughput error, worker_group: {worker_group}, worker_addr: {worker_addr}, error: {repr(exc)}, message: {str(exc)}",
            exc_info=exc
        )
    # finally:
    #     try:
    #         await asyncio.wait_for(
    #             redis_conn.aclose(), timeout=app_settings.redis_command_timeout
    #         )
    #     except Exception as exc:
    #         logging.error(
    #             f"get_worker_completion_throughput error in finally, worker_addr: {worker_addr}, error: {repr(exc)}, message: {str(exc)}",
    #             exc_info=exc
    #         )


    return completion_throughput

# 有些模型是直接启动了vllm的openai compatible server，请求需要被直接透传到这些模型上
def should_forward_to_openai_compatible(model_name: str) -> bool:
    if app_settings.forward_request_model_group is None or len(app_settings.forward_request_model_group) == 0:
        return False

    for proxy_model in app_settings.forward_request_model_group:
        if model_name == proxy_model:
            return True

    return False


async def check_rate_limit(worker_group: str, worker_addr:str) -> Optional[JSONResponse]:
    ret = None
    # 全局限流阈值
    throughput_threshold = app_settings.worker_completion_throughput_threshold
    if throughput_threshold <= 0:
        return ret

    # 组限流阈值
    if app_settings.ratelimiter_config_by_worker_group is not None and isinstance(app_settings.ratelimiter_config_by_worker_group, dict):
        ratelimiter_config = app_settings.ratelimiter_config_by_worker_group.get(worker_group, None)
        if ratelimiter_config is not None and isinstance(ratelimiter_config, RatelimiterConfig):
            group_throughput_threshold = ratelimiter_config.throughput_threshold
            if group_throughput_threshold is not None:
                if group_throughput_threshold == 0: # 该组不限速
                    return ret
                elif group_throughput_threshold > 0: # 该组限速
                    throughput_threshold = group_throughput_threshold

    completion_throughput = await get_worker_completion_throughput(worker_group, worker_addr)
    if completion_throughput is not None and isinstance(completion_throughput, float) and completion_throughput <= throughput_threshold:
        ret = create_error_response(
            ErrorCode.ENGINE_OVERLOADED,
            f"Hit rate limit, please try again later, group: {worker_group}, id: {completion_throughput}/{throughput_threshold}",
            status_code=429
        )
    return ret


@app.get("/v1/models", dependencies=[Depends(check_api_key)])
async def show_available_models():
    controller_address = app_settings.controller_address
    async with AsyncClientWithRequestId() as client:
        ret = await client.post(
            controller_address + "/refresh_all_workers",
            timeout=WORKER_TINY_API_TIMEOUT,
        )
        ret = await client.post(
            controller_address + "/list_models",
            timeout=WORKER_TINY_API_TIMEOUT,
        )
    models = ret.json()["models"]
    models.sort()
    # TODO: return real model permission details
    model_cards = []
    for m in models:
        model_cards.append(ModelCard(id=m, root=m, permission=[ModelPermission()]))
    return ModelList(data=model_cards)

# see https://docs.zuoyebang.cc/doc?fileId=1837129724218528527
def generate_session_id_zrole(request: ChatCompletionRequest) -> str:
    session_id = ""

    if not isinstance(request.system_ext, dict) or (not request.system_ext):
        return session_id

    user_id = request.system_ext.get("user_id", "")
    scene_id = request.system_ext.get("scene_id", "")
    mod_id = request.system_ext.get("mod_id", "")

    if user_id:
        session_values = {
            "user_id": user_id,
            "scene_id": scene_id,
            "mod_id": mod_id,
            "memory_name": request.system_ext.get("memory_name", ""),
            "memory_gender": request.system_ext.get("memory_gender", ""),
            "memory_relation_desc": request.system_ext.get("memory_relation_desc", ""),
        }
        session_info = json.dumps(session_values, sort_keys=True)
        session_id = hashlib.md5(session_info.encode()).hexdigest()

        logger.info(f"zroleplay session_info: {session_info}, session_id: {session_id}")

    return session_id


# see https://docs.zuoyebang.cc/doc?fileId=1837129724218528527
def generate_session_id_crushie(request: ChatCompletionRequest) -> str:
    session_id = ""
    if not isinstance(request.system_ext, dict) or (not request.system_ext):
        return session_id

    user_id = request.system_ext.get("uid", "")
    chat_id = request.system_ext.get("chat_id", "")
    if user_id:
        session_values = {
            "user_id": user_id,
            "chat_id": chat_id,
        }
        session_info = json.dumps(session_values, sort_keys=True)
        session_id = hashlib.md5(session_info.encode()).hexdigest()

        logger.info(f"crushie session_info: {session_info}, session_id: {session_id}")

    return session_id


# see https://docs.zuoyebang.cc/doc?fileId=1837129724218528527
def generate_session_id_crushie_summary(request: ChatCompletionRequest) -> str:
    session_id = ""
    if not isinstance(request.system_ext, dict) or (not request.system_ext):
        return session_id

    user_id = request.system_ext.get("uid", "")
    chat_id = request.system_ext.get("chat_id", "")
    task = request.system_ext.get("task", "")
    if user_id:
        session_values = {
            "user_id": user_id,
            "chat_id": chat_id,
            "task": task,
        }
        session_info = json.dumps(session_values, sort_keys=True)
        session_id = hashlib.md5(session_info.encode()).hexdigest()

        logger.info(f"crushie-summary session_info: {session_info}, session_id: {session_id}")

    return session_id


async def check_score_model_name(model_name: str) -> Optional[JSONResponse]:
    ret = None
    if model_name is None or model_name == "":
        ret = create_error_response(
            ErrorCode.INVALID_MODEL,
            f"invalid model name: {model_name}, value is empty",
        )
        return ret

    # 模型名称当前只支持 zroleplay-score
    if not model_name.startswith("zroleplay-score"):
        ret = create_error_response(
            ErrorCode.INVALID_MODEL,
            f"invalid model name: {model_name}, value is not zroleplay-score",
        )
        return ret

async def generate_sticky_session_id(request) -> str:
    if request is None:
        return ""
    if isinstance(request, ChatCompletionRequest):
        return generate_session_id_zrole(request=request)
    if isinstance(request, CompletionRequest):
        return generate_session_id_zrole(request=request)
    if isinstance(request, ScoreRequest):
        return ""
    if isinstance(request, ClassificationRequest):
        return ""
    return ""


async def handle_common_openai_http_request(
    request, raw_request: Request, endpoint_path: str,
    model_check_func=None
):
    """
    处理 score 和 classify 请求的完整流程
    返回最终的响应结果
    """
    # split request.model to model and adpater_name
    request.model, request.adapter_name = convert_model_name(request.model, request.adapter_name)

    # 处理 model_name
    model_name = request.model.split('/')[0]

    # 如果提供了模型检查函数，则执行检查
    if model_check_func:
        error_check_ret = await model_check_func(model_name)
        if error_check_ret is not None:
            logger.warn(f"invalid model, {error_check_ret.body}")
            return error_check_ret

    model_name = model_name.lower()

    # 处理请求头
    x_zlm_product_tag = raw_request.headers.get("x-aiwriting-product-tag", "") # 旧的场景id - zlm
    x_zrole_user_group = raw_request.headers.get("x-zrole-user-group", "") # 旧的场景id - zrole
    x_scenario_id = raw_request.headers.get("x-llm-scenario-id", "") # 新的场景id
    x_app_id = raw_request.headers.get("x-llm-app-id", "") # 新的app_id
    x_task_id = raw_request.headers.get("x-llm-task-id", "") # 新的task_id

    # 处理 sticky_session_id
    sticky_session_id = await generate_sticky_session_id(request=request)

    # 处理 user_scenario: 优先使用 x-scenario-id，如果 x-scenario-id 为空，则使用 x-aiwriting-product-tag
    user_scenario = ""
    # TODO: 处理 worker_group
    worker_group = ""
    if x_scenario_id is not None and x_scenario_id != "":
        user_scenario = x_scenario_id
    else:
        if model_name.startswith("zroleplay-score"):
            worker_group = model_name
            if x_zrole_user_group is not None and x_zrole_user_group != "":
                user_scenario = x_zrole_user_group.lower()
        elif model_name.startswith("zroleplay-keywords"):
            worker_group = model_name
            if x_zrole_user_group is not None and x_zrole_user_group != "":
                user_scenario = x_zrole_user_group.lower()
        elif model_name.startswith("zroleplay-childidentify"):
            worker_group = model_name
            if x_zrole_user_group is not None and x_zrole_user_group != "":
                user_scenario = x_zrole_user_group.lower()
        elif model_name.startswith("zroleplay-message-minor-classify"):
            worker_group = model_name
            if x_zrole_user_group is not None and x_zrole_user_group != "":
                user_scenario = x_zrole_user_group.lower()
        elif model_name.startswith("zroleplay"):
            if x_zrole_user_group is not None and x_zrole_user_group != "":
                worker_group = x_zrole_user_group.lower()
            user_scenario = "unknown"

            raise ValueError("zroleplay model not support yet")
        elif model_name.startswith("zlm-") or model_name.startswith("strategy-") or model_name.startswith("aizuowen-strategy-"):
            worker_group = model_name
            if x_zlm_product_tag is not None and x_zlm_product_tag != "":
                user_scenario = x_zlm_product_tag
        else:
            user_scenario = "unknown"

    # 获取 worker_addr
    worker_addr = await get_worker_address(model_name, worker_group, sticky_session_id, http_request=raw_request)
    if worker_addr is None:
        return create_error_response(
            ErrorCode.INTERNAL_ERROR,
            f"internal error, failed to select worker, model: {model_name}, group: {worker_group}",
            status_code=500
        )

    # 构建 payload 和 headers
    payload = request.model_dump()
    headers = {
        "User-Agent": "OpenAI API Server",
        "x-llm-user-scenario": user_scenario,
        "x-llm-app-id": x_app_id,
        "x-llm-task-id": x_task_id,
        "x-request-id": get_request_id(),
        "x_bd_logid": get_log_id(),
        "tracecode": get_trace_code(),
        "Uber-Trace-Id": get_uber_trace_id(),
        "x-zyb-stress-flag": get_stress_flag(),
        "x-sticky-session-id": sticky_session_id,
    }

    # 执行HTTP请求
    url = worker_addr + endpoint_path
    # tcp_connector = aiohttp.TCPConnector(limit=200, keepalive_timeout=15)
    generate_timeout = aiohttp.ClientTimeout(total=WORKER_API_TIMEOUT)

    logger.info(f"worker request data, url: {url}, headers: {json.dumps(headers)}, payload: {json.dumps(payload)}")
    async with aiohttp.ClientSession(
            connector=get_tcp_connector(),
            timeout=generate_timeout,
            connector_owner=False,
        ) as session:

        try:
            async with session.post(url=url, json=payload, headers=headers) as response:
                if 400 <= response.status < 500 or response.status == 596: # 596 is the status code for rate limit
                    error_text = await response.text()
                    logger.warning(f"Worker request failed with status {response.status}, model: {model_name}, worker_addr: {worker_addr}, group: {worker_group}, error_msg: {error_text}")
                    return create_error_response(response.status, error_text, response.status)
                elif response.status >= 500:
                    error_text = await response.text()
                    logger.error(f"worker response with status code: {response.status}, model: {model_name}, worker_addr: {worker_addr}, group: {worker_group}, error_msg: {error_text}")
                    return create_error_response(response.status, "request worker server error", response.status)
                else:
                    # TODO: handle stream response
                    content = await response.json()
                    logger.info(f"worker response success, model: {model_name}, worker_addr: {worker_addr}, group: {worker_group}, response: {content}")
                    return content
        except Exception as e:
            logger.error(f"worker request error, model: {model_name}, worker_addr: {worker_addr}, group: {worker_group}, error: {str(e)}", exc_info=e)
            return create_error_response(500, "unknown request worker server error", 500)


@app.post("/v1/score", dependencies=[Depends(check_api_key)])
async def create_score(request: ScoreRequest, raw_request: Request):
    logging.info(f"received score request, headers: {raw_request.headers}, request: {request}")

    # 使用统一函数处理完整流程
    return await handle_common_openai_http_request(request, raw_request, "/score", check_score_model_name)


@app.post("/v1/classify", dependencies=[Depends(check_api_key)])
async def create_classify(request: ClassificationRequest, raw_request: Request):
    logging.info(f"received classify request, headers: {raw_request.headers}, request: {request}")

    # 使用统一函数处理完整流程（classify不需要模型检查函数）
    return await handle_common_openai_http_request(request, raw_request, "/classify", None)

@app.post("/v1/chat/classify", dependencies=[Depends(check_api_key)])
async def create_classify(request: ChatClassificationRequest, raw_request: Request):
    logging.info(f"received chat classify request, headers: {raw_request.headers}, request: {request}")

    # zroleplay system_ext add messages field
    if request.model.startswith("zroleplay") and request.system_ext and request.system_ext.get("messages", None) is None:
        request.system_ext["messages"] = request.messages

    return await handle_common_openai_http_request(request, raw_request, "/chat/classify", None)

@app.post("/v1/keywords", dependencies=[Depends(check_api_key)])
@api_completions_exception_handler(logger)
async def extract_keywords(request: KeywordsRequest, raw_request: Request):
    logging.info(f"received keywords request, headers: {raw_request.headers}, request: {request}")

    # 使用统一函数处理完整流程
    return await handle_common_openai_http_request(request, raw_request, "/keywords", None)

@app.post("/v1/chat/completions", dependencies=[Depends(check_api_key)])
@api_completions_exception_handler(logger)
async def create_chat_completion(
    http_request: Request,
    request: ChatCompletionRequest,
    x_zrole_user_group: Annotated[str | None, Header(alias="x-zrole-user-group")] = None,
    x_zlm_product_tag: Annotated[str | None, Header(alias="x-aiwriting-product-tag")] = None,
    x_app_id: Annotated[str | None, Header(alias="x-app-id")] = None,
    x_llm_app_id: Annotated[str | None, Header(alias="x-llm-app-id")] = None,
    x_llm_user_group: Annotated[str | None, Header(alias="x-llm-user-group")] = None,
    x_scenario_id: Annotated[str | None, Header(alias="x-scenario-id")] = None,
    x_task_id: Annotated[str | None, Header(alias="x-task-id")] = None
):
    logging.info(f"HTTP_Headers: {http_request.headers}")
    """Creates a completion for the chat message"""
    error_check_ret = await check_model(request)
    if error_check_ret is not None:
        logger.warn(f"invalid model, {error_check_ret.body}")
        return error_check_ret
    error_check_ret = check_requests(request)
    if error_check_ret is not None:
        logger.warn(f"invalid request, {error_check_ret.body}")
        return error_check_ret

    # 优先使用新的请求头，如果新的请求头为空，则使用旧的请求头
    if x_llm_app_id is not None and x_llm_app_id != "":
        x_app_id = x_llm_app_id.lower()
    if x_llm_user_group is not None and x_llm_user_group != "":
        x_zrole_user_group = x_llm_user_group.lower()

    logger.info(f"DEBUG - x_zrole_user_group: {x_zrole_user_group}, x_zlm_product_tag: {x_zlm_product_tag}, x_app_id: {x_app_id}, x_llm_app_id: {x_llm_app_id}, x_llm_user_group: {x_llm_user_group}, x_scenario_id: {x_scenario_id}, x_task_id: {x_task_id}")

    # TODO REFACTOR 1 BEGIN: 将 model_name 和 worker_group 的逻辑抽离出来

    # split request.model to model and adpater_name
    request.model, request.adapter_name = convert_model_name(request.model, request.adapter_name)

    model_name = request.model.split('/')[0]
    request_model_name = model_name

    request.stream_options = convert_stream_options(request.stream_options, model_name)
    # FIXME
    worker_group = None
    model_name = model_name.lower()
    model_version = None
    request.sticky_session_id = ""
    if x_scenario_id is not None and x_scenario_id != "":
        user_scenario = x_scenario_id
    elif x_zlm_product_tag is not None and x_zlm_product_tag != "":
        user_scenario = x_zlm_product_tag
    else:
        user_scenario = "unknown"

    if model_name.startswith("zlm"):
        worker_group = model_name.lower()
        user_scenario = x_zlm_product_tag
    elif model_name.startswith("aizuowen-strategy") or model_name.startswith("strategy-"):
        # 统一为 strategy-xxx，比如: strategy-azw-v, strategy-gkai-v
        worker_group = model_name.lower()
    elif model_name.startswith("zroleplay-imagetag"):
        worker_group = model_name.lower()
    elif model_name.startswith("zroleplay-paralang"):
        worker_group = model_name.lower()
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay-thinking"):
        model_name = model_name.lower()
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        if user_scenario is not None and user_scenario.strip() != "":
            # 如果 user_scenario 中包含 @，则认为 user_scenario 是完整的 worker_group，否则需要拼接
            if user_scenario.count("@") != 0:
                worker_group = user_scenario
            else:
                worker_group = model_name + "@" + user_scenario
        else:
            worker_group = model_name
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay-score"):
        worker_group = model_name.lower()
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay-summary"):
        model_name = model_name.lower()
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        if user_scenario is not None and user_scenario.strip() != "":
            # 如果 user_scenario 中包含 @，则认为 user_scenario 是完整的 worker_group，否则需要拼接
            if user_scenario.count("@") != 0:
                worker_group = user_scenario
            else:
                worker_group = model_name + "@" + user_scenario
        else:
            worker_group = model_name
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay-embedding"):
        worker_group = model_name.lower()
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay"):
        worker_group = x_zrole_user_group.lower() if x_zrole_user_group else None
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        # TODO
        # zroleplay使用带@的组策略，与其他不同的是zroleplay组一定会有group（无@），直接取作为兜底而不是用model_name
        # model_name = model_name.lower()
        # if user_scenario is not None and user_scenario.strip() != "":
        #     # 如果 user_scenario 中包含 @，则认为 user_scenario 是完整的 worker_group，否则需要拼接
        #     if user_scenario.count("@") != 0:
        #         worker_group = user_scenario
        #     else:
        #         worker_group = model_name + "@" + user_scenario
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("crushie"):
        worker_group = model_name.lower()
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        if user_scenario is not None and user_scenario.strip() != "":
            # 如果 user_scenario 中包含 @，则认为 user_scenario 是完整的 worker_group，否则需要拼接
            if user_scenario.count("@") != 0:
                worker_group = user_scenario
            else:
                worker_group = model_name + "@" + user_scenario
        else:
            worker_group = model_name

        # initialize sticky session id for crushie models
        if model_name.startswith("crushie-summary"):
            request.sticky_session_id = generate_session_id_crushie_summary(request=request)
        elif model_name.startswith("crushie"):
            request.sticky_session_id = generate_session_id_crushie(request=request)
    elif model_name.startswith("pooca"):
        worker_group = model_name.lower()
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        if user_scenario is not None and user_scenario.strip() != "":
            # 如果 user_scenario 中包含 @，则认为 user_scenario 是完整的 worker_group，否则需要拼接
            if user_scenario.count("@") != 0:
                worker_group = user_scenario
            else:
                worker_group = model_name + "@" + user_scenario
        else:
            worker_group = model_name
    else:
        raise ValueError(f"invalid model name: {model_name}")

    
    worker_addr = await get_worker_address(model_name, worker_group, request.sticky_session_id, http_request=http_request)

    # REFACTOR 1 END

    error_check_ret = await check_rate_limit(worker_group, worker_addr)
    if error_check_ret is not None:
        logger.warn(f"hit rate_limit, worker_group: {worker_group}, worker_addr: {worker_addr}, {error_check_ret.body}")
        return error_check_ret

    # TODO REFACTOR zlm-vl-v related codes
    should_forward = should_forward_to_openai_compatible(model_name)
    if "zlm-vl-v" in model_name or should_forward:
        logger.info(f"forward request to worker: {worker_addr}, model: {model_name}, group: {worker_group}, should_forward_to_openai_compatible: {should_forward}")
        # Add BOS token if text prompt only, to fix bug in vllm serve which
        # won't add bos for pure text prompt.
        add_special_tokens = True
        for message in request.messages:
            if isinstance(message, dict) and isinstance(
                    message.get("content", None), list):
                add_special_tokens = all(
                    content.get("type", None) != "image_url" for
                    content in message["content"]
                )
            if not add_special_tokens:
                break
        payload = {
            "model": model_name,
            "messages": request.messages,
            "temperature": request.temperature,
            "top_p": request.top_p,
            "frequency_penalty": request.frequency_penalty,
            "presence_penalty": request.presence_penalty,
            "max_tokens": request.max_tokens,
            "logprobs": request.logprobs,
            "stream": request.stream,
            "ignore_eos": request.ignore_eos,
            "seed": request.seed,
            "tools": request.tools,
            "tool_choice": request.tool_choice,
            "enable_thinking": request.enable_thinking,
            "adapter_name": request.adapter_name,
            "thinking_budget": request.thinking_budget,
            "chat_template_kwargs": request.chat_template_kwargs,
            "add_special_tokens": add_special_tokens
        }
        if request.min_tokens is not None:
            payload["min_tokens"] = request.min_tokens

        request_headers = {
            "User-Agent": "OpenAI API Server",
            "x-request-id": get_request_id(),
            "x_bd_logid": get_log_id(),
            "tracecode": get_trace_code(),
            "Uber-Trace-Id": get_uber_trace_id(),
            "x-sticky-session-id": request.sticky_session_id
        }
        # logging.info(f"request_headers: {request_headers}, payload: {payload}")

        if get_stress_flag():
            request_headers["X-Zyb-Ctx-Stress-Flag"] = get_stress_flag()
        worker_addr = worker_addr + "/v1/chat/completions"
        if should_forward:
            worker_addr += "?forward_to_openai_compatible=1"

        if request.stream:
            generator = stream_generator(
                request_model_name=request_model_name,
                payload=payload,
                headers=request_headers,
                worker_group=worker_group,
                worker_addr=worker_addr,
                request=request,
                chat_mode=True,
                user_scenario=user_scenario,
                x_app_id=x_app_id,
                x_task_id=x_task_id
            )
            return StreamingResponse(generator, media_type="text/event-stream")

        # Nonstream mode
        return await nonstream_generator(
            request_model_name=request_model_name,
            payload=payload,
            headers=request_headers,
            worker_group=worker_group,
            worker_addr=worker_addr,
            request=request,
            chat_mode=True,
            user_scenario=user_scenario,
            x_app_id=x_app_id,
            x_task_id=x_task_id
        )

    gen_params = await get_gen_params(
        request.model,
        worker_addr,
        request.messages,
        temperature=request.temperature,
        top_p=request.top_p,
        min_tokens=request.min_tokens,
        max_tokens=request.max_tokens,
        echo=False,
        logprobs=request.logprobs,
        stream=request.stream,
        stop=request.stop,
        repetition_penalty=request.repetition_penalty,
        len_penalty=request.len_penalty,
        presence_penalty=request.presence_penalty,
        frequency_penalty=request.frequency_penalty,
        adapter_name=request.adapter_name,
        system_ext=request.system_ext,
        enable_thinking=request.enable_thinking,
        thinking_budget=request.thinking_budget,
        top_logprobs=request.top_logprobs,
        ignore_eos=request.ignore_eos,
    )

    error_check_ret = await check_length(
        request,
        gen_params["prompt"],
        gen_params["max_new_tokens"],
        worker_addr,
    )

    if error_check_ret is not None:
        logger.warn(f"invalid length, {error_check_ret.body}")
        return error_check_ret

    if request.stream:
        if request.n > 1:
            generator = parallel_chat_completion_stream_generator(
                request_model_name=request_model_name,
                model_name=request.model,
                gen_params=gen_params,
                n=request.n,
                worker_group=worker_group,
                worker_addr=worker_addr,
                request=request,
                user_scenario=user_scenario,
                x_app_id=x_app_id,
                x_task_id=x_task_id,
            )
        else:
            generator = chat_completion_stream_generator(
                request_model_name=request_model_name,
                model_name=request.model,
                gen_params=gen_params,
                n=request.n,
                worker_group=worker_group,
                worker_addr=worker_addr,
                request=request,
                user_scenario=user_scenario,
                x_app_id=x_app_id,
                x_task_id=x_task_id,
            )
        return StreamingResponse(generator, media_type="text/event-stream")

    choices = []
    chat_completions = []
    for i in range(request.n):
        content = asyncio.create_task(
            generate_completion(
                request_model_name=request_model_name,
                payload=gen_params,
                worker_addr=worker_addr,
                x_app_id=x_app_id,
                user_scenario=user_scenario,
            )
        )
        chat_completions.append(content)
    try:
        all_tasks = await asyncio.gather(*chat_completions)
    except Exception as exc:
        logger.error(f"internal error, {str(exc)}", exc_info=exc)
        return create_error_response(ErrorCode.INTERNAL_ERROR, str(exc))

    usage = UsageInfo()
    for i, content in enumerate(all_tasks):
        if content["error_code"] != 0:
            logger.error(f"generate_completion fail, error_code: {content['error_code']}, text: {content['text']}")
            return create_error_response(content["error_code"], content["text"])
        choices.append(
            ChatCompletionResponseChoice(
                index=i,
                logprobs=content.get("logprobs", None),
                message=ChatMessage(role="assistant", content=content.get("text", "").strip(), reasoning_content=content.get("reasoning_text", "").strip()),
                finish_reason=content.get("finish_reason", "stop"),
            )
        )
        if "usage" in content:
            task_usage = UsageInfo.parse_obj(content["usage"])
            usage = accumulate_usage(usage, task_usage)

        infer_pod_name = content.get("pod_name", '')
        model_version = content.get("model_version", 'unknown')
        first_cost = round(content["usage"].get("first_cost"), 2)
        total_cost = round(content["usage"].get("cost"), 2)
        prompt_tokens = content["usage"].get("prompt_tokens")
        output_completion_tokens = content["usage"].get("completion_tokens")
        reasoning_completion_tokens = content["usage"].get("reasoning_completion_tokens", 0)
        content_completion_tokens = content["usage"].get("content_completion_tokens", output_completion_tokens)
        output_total_tokens = content["usage"].get("total_tokens")
        cache_hit_ratio = content["usage"].get("cache_hit_ratio")
        output_prompt = content["text"].strip()
        reasoning_output_completion = content.get("reasoning_text", "").strip()

        completion_throughput = round(output_completion_tokens / total_cost, 2)
        uda_data = json.dumps({
            "first_cost": first_cost,
            "total_cost": total_cost,
            "request": request.dict(),
            "input_prompt": gen_params["prompt"],
            "output_completion": reasoning_output_completion+output_prompt,
            "reasoning_output_completion": reasoning_output_completion,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": output_completion_tokens,
            "content_completion_tokens": content_completion_tokens,
            "reasoning_completion_tokens": reasoning_completion_tokens,
            "total_tokens": output_total_tokens,
            "completion_throughput": completion_throughput,
            "cache_hit_ratio": cache_hit_ratio,
            "worker_addr": worker_addr,
            "model_version": model_version,
            "user_scenario": user_scenario,
            "adapter_name": gen_params["adapter_name"],
            "app_id": x_app_id,
            "task_id": x_task_id,
            "infer_pod": infer_pod_name,
        })
        logger.info(uda_data, extra={'uda': True})
        await set_worker_completion_throughput(
            worker_group=worker_group,
            worker_addr=worker_addr,
            completion_throughput=completion_throughput,
        )

    return ChatCompletionResponse(
        model=request.model, adapter_name=gen_params["adapter_name"], choices=choices, usage=usage)

@typing_extensions.deprecated('The `chat_completion_stream_generator` method is to be deprecated, use `parallel_chat_completion_stream_generator` instead', category=None)
@api_stream_generator_exception_handler(logger)
async def chat_completion_stream_generator(
    request_model_name: str,
    model_name: str,
    gen_params: Dict[str, Any],
    n: int,
    worker_group: str,
    worker_addr: str,
    request: ChatCompletionRequest,
    user_scenario: str = None,
    x_app_id: str = None,
    x_task_id: str = None,
) -> Generator[str, Any, None]:
    """
    Event stream format:
    https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events#event_stream_format
    """
    assert request_model_name is not None and request_model_name != ""

    id = f"chatcmpl-{shortuuid.random()}"
    finish_stream_events = []
    for i in range(n):
        first_cost = 0
        total_cost = 0
        output_prompt = ""
        prompt_tokens = 0
        output_completion_tokens = 0
        output_total_tokens = 0

        previous_text = ""
        previous_reasoning_text = ""
        output_completion = ""
        previous_logprobs_idx = 0
        reasoning_output_completion = ""

        has_default_message_send = False
        infer_pod_name = ""
        model_version = 'unknown'
        cache_hit_ratio = 0.0
        start_time = time.time()
        request_headers = {
            "x-sticky-session-id": request.sticky_session_id
        }
        async for content in api_call_worker_generate_stream(
                gen_params, worker_addr, headers=request_headers):
            if first_cost == 0:
                first_cost = round(time.time() - start_time, 2)
            total_cost = round(time.time() - start_time, 2)
            if content["error_code"] != 0:
                err = ErrorResponse(code=content["error_code"], message=content["text"])
                yield f"data: {json.dumps(err.dict(), ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"
                infer_api_metrics.log_error_request({
                    "is_stress": get_is_stress(), "status_code": content["error_code"]
                })
                return

            if not has_default_message_send:
                # First chunk with role
                choice_data = ChatCompletionResponseStreamChoice(
                    index=i,
                    logprobs=None,
                    delta=DeltaMessage(role="assistant"),
                    finish_reason=None,
                )
                chunk = ChatCompletionStreamResponse(
                    id=id, choices=[choice_data], model=model_name,
                    adapter_name=gen_params["adapter_name"], usage=UsageInfo()
                )
                yield f"data: {json.dumps(chunk.model_dump(exclude_unset=True), ensure_ascii=False)}\n\n"

                has_default_message_send = True

            decoded_unicode = content["text"].replace("\ufffd", "").strip()
            delta_text = decoded_unicode[len(previous_text) :]
            previous_text = decoded_unicode

            reasoning_decoded_unicode = content.get("reasoning_text", "").replace("\ufffd", "").strip()
            delta_reasoning_text = reasoning_decoded_unicode[len(previous_reasoning_text):]
            previous_reasoning_text = reasoning_decoded_unicode
            next_previous_logprobs_idx = previous_logprobs_idx
            logprobs = None
            if (ctx_logprobs := content.get("logprobs", None)):
                logprobs = {}
                for k, v in ctx_logprobs.items():
                    logprobs[k] = v[previous_logprobs_idx:]
                    next_previous_logprobs_idx = len(v)

            if len(delta_text) == 0:
                delta_text = None
            if len(delta_reasoning_text) == 0:
                delta_reasoning_text = None
            choice_data = ChatCompletionResponseStreamChoice(
                index=i,
                delta=DeltaMessage(content=delta_text, reasoning_content=delta_reasoning_text),
                logprobs=logprobs,
                finish_reason=content.get("finish_reason", None),
            )
            infer_pod_name = content.get("pod_name", '')
            model_version = content.get("model_version", 'unknown')
            prompt_tokens = content["usage"].get("prompt_tokens")
            output_completion_tokens = content["usage"].get("completion_tokens")
            reasoning_completion_tokens = content["usage"].get("reasoning_completion_tokens", 0)
            content_completion_tokens = content["usage"].get("content_completion_tokens", output_completion_tokens)
            output_total_tokens = content["usage"].get("total_tokens")
            cache_hit_ratio = content["usage"].get("cache_hit_ratio")

            chunk = ChatCompletionStreamResponse(
                id=id, choices=[choice_data], model=model_name,
                adapter_name = gen_params["adapter_name"], usage = UsageInfo(),
            )


            if is_chunk_contain_usage(request.stream_options, content.get("finish_reason", None)):
                chunk.usage = UsageInfo(
                    prompt_tokens=prompt_tokens,
                    completion_tokens=output_completion_tokens,
                    total_tokens=output_total_tokens
                )

            if delta_reasoning_text is not None:
                reasoning_output_completion = reasoning_output_completion + delta_reasoning_text
            if delta_text != None:
                output_completion = output_completion + delta_text

            if delta_text is None and delta_reasoning_text is None:
                if content.get("finish_reason", None) is not None:
                    finish_stream_events.append(chunk)
                continue
            previous_logprobs_idx = next_previous_logprobs_idx
            yield f"data: {json.dumps(chunk.model_dump(exclude_unset=True), ensure_ascii=False)}\n\n"

        completion_throughput = round(output_completion_tokens / total_cost, 2)
        uda_data = json.dumps({
            "first_cost": first_cost,
            "total_cost": total_cost,
            "request": request.dict(),
            "input_prompt": gen_params["prompt"],
            "system_ext": gen_params["system_ext"],
            "output_completion": reasoning_output_completion+output_completion,
            "reasoning_output_completion": reasoning_output_completion,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": output_completion_tokens,
            "content_completion_tokens": content_completion_tokens,
            "reasoning_completion_tokens": reasoning_completion_tokens,
            "total_tokens": output_total_tokens,
            "completion_throughput": completion_throughput,
            "cache_hit_ratio": cache_hit_ratio,
            "worker_addr": worker_addr,
            "model_version": model_version,
            "user_scenario": user_scenario,
            "adapter_name": gen_params["adapter_name"],
            "app_id": x_app_id,
            "task_id": x_task_id,
            "infer_pod": infer_pod_name,
        })
        logger.info(uda_data, extra={'uda': True})
        stats = Stats(first_cost, total_cost, prompt_tokens, output_completion_tokens)
        infer_api_metrics.log_prometheus(
            stats,
            {
                "model_name": model_version,
                "adapter_name": gen_params["adapter_name"],
                "app_id": x_app_id,
                "is_stress": get_is_stress(),
                "user_scenario": user_scenario,
                "request_model_name": request_model_name
            }
        )
        await set_worker_completion_throughput(
            worker_group=worker_group,
            worker_addr=worker_addr,
            completion_throughput=completion_throughput,
        )

    # There is not "content" field in the last delta message, so exclude_none to exclude field "content".
    finish_stream_events = repackage_finish_stream_events(finish_stream_events, request.stream_options)
    for finish_chunk in finish_stream_events:
        yield f"data: {json.dumps(finish_chunk.model_dump(exclude_none=True), ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"

def task_cancel_catcher(func):
    async def wrapper(*args, **kwargs):
        try:
            result = await func(*args, **kwargs)
            return result
        except asyncio.CancelledError:
            logger.warning("Task Cancelled")
        except Exception as e:
            raise
        return None
    return wrapper

@task_cancel_catcher
async def single_chat_completion_producer(
    request_model_name: str,
    request_id: str,
    choice_idx: int,
    queue: asyncio.Queue,
    model_name: str,
    gen_params: Dict[str, Any],
    worker_group: str,
    worker_addr: str,
    request: ChatCompletionRequest,
    user_scenario: str = None,
    x_app_id: str = None,
    x_task_id: str = None
):
    assert request_model_name is not None and request_model_name != ""

    first_cost = 0
    total_cost = 0
    prompt_tokens = 0
    output_completion_tokens = 0
    output_total_tokens = 0

    previous_text = ""
    previous_reasoning_text = ""
    output_completion = ""
    reasoning_output_completion = ""
    previous_logprobs_idx = 0

    infer_pod_name = ""
    model_version = 'unknown'
    cache_hit_ratio = 0.0
    start_time = time.time()
    request_headers = {
        "x-sticky-session-id": request.sticky_session_id
    }
    async for content in api_call_worker_generate_stream(
            gen_params, worker_addr, headers=request_headers):
        if first_cost == 0:
            first_cost = round(time.time() - start_time, 2)
        total_cost = round(time.time() - start_time, 2)
        err = check_stream_content(content)
        if err is not None:
            await queue.put(err)
            return

        decoded_unicode = content["text"].replace("\ufffd", "").strip()
        delta_text = decoded_unicode[len(previous_text) :]
        previous_text = decoded_unicode

        reasoning_decoded_unicode = content.get("reasoning_text", "").replace("\ufffd", "").strip()
        delta_reasoning_text = reasoning_decoded_unicode[len(previous_reasoning_text):]
        previous_reasoning_text = reasoning_decoded_unicode
        next_previous_logprobs_idx = previous_logprobs_idx
        logprobs = None
        if (ctx_logprobs := content.get("logprobs", None)):
            logprobs = {}
            for k, v in ctx_logprobs.items():
                logprobs[k] = v[previous_logprobs_idx:]
                next_previous_logprobs_idx = len(v)

        if len(delta_text) == 0:
            delta_text = None
        if len(delta_reasoning_text) == 0:
            delta_reasoning_text = None
        choice_data = ChatCompletionResponseStreamChoice(
            index=choice_idx,
            delta=DeltaMessage(content=delta_text, reasoning_content=delta_reasoning_text),
            logprobs=logprobs,
            finish_reason=content.get("finish_reason", None),
        )

        infer_pod_name = content.get("pod_name", '')
        model_version = content.get("model_version", 'unknown')
        prompt_tokens = content["usage"].get("prompt_tokens")
        output_completion_tokens = content["usage"].get("completion_tokens")
        reasoning_completion_tokens = content["usage"].get("reasoning_completion_tokens", 0)
        content_completion_tokens = content["usage"].get("content_completion_tokens", output_completion_tokens)
        output_total_tokens = content["usage"].get("total_tokens")
        cache_hit_ratio = content["usage"].get("cache_hit_ratio")

        chunk = ChatCompletionStreamResponse(
            id=request_id, choices=[choice_data], model=model_name,
            adapter_name = gen_params["adapter_name"], usage=UsageInfo()
        )

        if is_chunk_contain_usage(request.stream_options, content.get("finish_reason", None)):
            chunk.usage = UsageInfo(
                prompt_tokens=prompt_tokens,
                completion_tokens=output_completion_tokens,
                total_tokens=output_total_tokens
            )

        if delta_reasoning_text is not None:
            reasoning_output_completion = reasoning_output_completion + delta_reasoning_text
        if delta_text != None:
            output_completion = output_completion + delta_text

        if delta_text is None and delta_reasoning_text is None:
            if content.get("finish_reason", None) is not None:
                await queue.put(chunk)
            continue

        previous_logprobs_idx = next_previous_logprobs_idx
        await queue.put(chunk)

    completion_throughput = round(output_completion_tokens / total_cost, 2)
    uda_data = json.dumps({
        "first_cost": first_cost,
        "total_cost": total_cost,
        "request": request.dict(),
        "input_prompt": gen_params["prompt"],
        "system_ext": gen_params["system_ext"],
        "output_completion": reasoning_output_completion+output_completion, ## TODO 判断保持原有逻辑，output就是总的产生文本
        "reasoning_output_completion": reasoning_output_completion,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": output_completion_tokens,
        "content_completion_tokens": content_completion_tokens,
        "reasoning_completion_tokens": reasoning_completion_tokens,
        "total_tokens": output_total_tokens,
        "completion_throughput": completion_throughput,
        "cache_hit_ratio": cache_hit_ratio,
        "worker_addr": worker_addr,
        "model_version": model_version,
        "user_scenario": user_scenario,
        "adapter_name": gen_params["adapter_name"],
        "app_id": x_app_id,
        "task_id": x_task_id,
        "infer_pod": infer_pod_name,
    })
    logger.info(uda_data, extra={'uda': True})
    stats = Stats(first_cost, total_cost, prompt_tokens, output_completion_tokens)
    infer_api_metrics.log_prometheus(
        stats,
        {
            "model_name": model_version,
            "adapter_name": gen_params["adapter_name"],
            "app_id": x_app_id,
            "is_stress": get_is_stress(),
            "user_scenario": user_scenario,
            "request_model_name": request_model_name
        }
    )
    await set_worker_completion_throughput(
        worker_group=worker_group,
        worker_addr=worker_addr,
        completion_throughput=completion_throughput,
    )
    await queue.put(None) #结束信号

@api_stream_generator_exception_handler(logger)
async def parallel_chat_completion_stream_generator(
    request_model_name: str,
    model_name: str,
    gen_params: Dict[str, Any],
    n: int,
    worker_group: str,
    worker_addr: str,
    request: ChatCompletionRequest,
    user_scenario: str = None,
    x_app_id: str = None,
    x_task_id: str = None,
) -> Generator[str, Any, None]:
    """
    Event stream format:
    https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events#event_stream_format
    """
    assert request_model_name is not None and request_model_name != ""

    request_id = f"chatcmpl-{shortuuid.random()}"
    finish_stream_events = []
    queue = asyncio.Queue()
    for idx in range(n):
        # First chunk with role
        choice_data = ChatCompletionResponseStreamChoice(
            index=idx,
            logprobs=None,
            delta=DeltaMessage(role="assistant"),
            finish_reason=None,
        )
        chunk = ChatCompletionStreamResponse(
            id=request_id, choices=[choice_data], model=model_name,
            adapter_name=gen_params["adapter_name"], usage=UsageInfo()
        )
        yield f"data: {json.dumps(chunk.model_dump(exclude_unset=True), ensure_ascii=False)}\n\n"

    '''并行处理多请求
    由于n个请求的上文相同，为最大化利用prefix_cache减少prefill时间
    idx=0的first_task启动，从queue中可以拿到首字后说明推理首字完成，可以共用prefix_cache
    然后idx=[1:n]的请求启动，并将first_task整合到一个all_tasks的列表中，进行后续处理
    '''
    first_task = asyncio.create_task(single_chat_completion_producer(
        request_model_name=request_model_name,
        request_id=request_id,
        choice_idx=0,
        queue=queue,
        model_name=model_name,
        gen_params=gen_params,
        worker_group=worker_group,
        worker_addr=worker_addr,
        request=request,
        user_scenario=user_scenario,
        x_app_id=x_app_id,
        x_task_id=x_task_id
    ))
    resp = await queue.get() # 获得首字返回
    all_tasks = [asyncio.create_task(single_chat_completion_producer(
        request_model_name=request_model_name,
        request_id=request_id,
        choice_idx=i,
        queue=queue,
        model_name=model_name,
        gen_params=gen_params,
        worker_group=worker_group,
        worker_addr=worker_addr,
        request=request,
        user_scenario=user_scenario,
        x_app_id=x_app_id,
        x_task_id=x_task_id
    )) for i in range(1, n)]
    all_tasks.append(first_task)
    completed = 0
    while True:
        if isinstance(resp, ErrorResponse):
            for task in all_tasks:
                task.cancel()
            yield f"data: {json.dumps(resp.model_dump(), ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
            infer_api_metrics.log_error_request({
                "is_stress": get_is_stress(), "status_code": resp.code
            })
            return
        if resp is None:
            completed += 1
        elif isinstance(resp, ChatCompletionStreamResponse) and len(resp.choices) == 1:
            if resp.choices[0].finish_reason is None:
                yield f"data: {json.dumps(resp.model_dump(exclude_unset=True), ensure_ascii=False)}\n\n"
            else:
                finish_stream_events.append(resp)
        else:
            logging.error(f"unexcepted ChatCompletionStreamResponse resp: {resp}")
            yield "data: [DONE]\n\n"
            return

        if completed == n:
            break

        # TODO add timeout for queue.get()
        resp = await queue.get()
        queue.task_done()

    # There is not "content" field in the last delta message, so exclude_none to exclude field "content".
    finish_stream_events = repackage_finish_stream_events(finish_stream_events, request.stream_options)
    for finish_chunk in finish_stream_events:
        yield f"data: {json.dumps(finish_chunk.model_dump(exclude_none=True), ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


@app.post("/v1/completions", dependencies=[Depends(check_api_key)])
@api_completions_exception_handler(logger)
async def create_completion(
    http_request: Request,
    request: CompletionRequest,
    x_zrole_user_group: Annotated[str | None, Header(alias="x-zrole-user-group")] = None,
    x_zlm_product_tag: Annotated[str | None, Header(alias="x-aiwriting-product-tag")] = None,
    x_app_id: Annotated[str | None, Header(alias="x-app-id")] = None,
    x_llm_app_id: Annotated[str | None, Header(alias="x-llm-app-id")] = None,
    x_llm_user_group: Annotated[str | None, Header(alias="x-llm-user-group")] = None,
    x_scenario_id: Annotated[str | None, Header(alias="x-scenario-id")] = None,
    x_task_id: Annotated[str | None, Header(alias="x-task-id")] = None
):
    logging.info(f"HTTP_Headers: {http_request.headers}")
    error_check_ret = await check_model(request)
    if error_check_ret is not None:
        logger.warn(f"invalid model, {error_check_ret.body}")
        return error_check_ret
    error_check_ret = check_requests(request)
    if error_check_ret is not None:
        logger.warn(f"invalid request, {error_check_ret.body}")
        return error_check_ret

    # 优先使用新的请求头，如果新的请求头为空，则使用旧的请求头
    if x_llm_app_id is not None and x_llm_app_id != "":
        x_app_id = x_llm_app_id.lower()
    if x_llm_user_group is not None and x_llm_user_group != "":
        x_zrole_user_group = x_llm_user_group.lower()

    logger.info(f"DEBUG - x_zrole_user_group: {x_zrole_user_group}, x_zlm_product_tag: {x_zlm_product_tag}, x_app_id: {x_app_id}, x_llm_app_id: {x_llm_app_id}, x_llm_user_group: {x_llm_user_group}, x_scenario_id: {x_scenario_id}, x_task_id: {x_task_id}")

    # TODO REFACTOR 1 BEGIN: 将 model_name 和 worker_group 的逻辑抽离出来

    # split request.model to model and adpater_name
    request.model, request.adapter_name = convert_model_name(request.model, request.adapter_name)

    request.prompt = process_input(request.model, request.prompt)

    model_name = request.model.split('/')[0]
    request_model_name = model_name

    request.stream_options = convert_stream_options(request.stream_options, model_name)
    # FIXME
    worker_group = None
    model_name = model_name.lower()
    infer_pod_name = ""
    model_version = None
    request.sticky_session_id = ""
    if x_scenario_id is not None and x_scenario_id != "":
        user_scenario = x_scenario_id
    elif x_zlm_product_tag is not None and x_zlm_product_tag != "":
        user_scenario = x_zlm_product_tag
    else:
        user_scenario = "unknown"

    if model_name.startswith("zlm"):
        worker_group = model_name.lower()
        user_scenario = x_zlm_product_tag
    elif model_name.startswith("aizuowen-strategy") or model_name.startswith("strategy-"):
        # 统一为 strategy-xxx，比如: strategy-azw-v, strategy-gkai-v
        worker_group = model_name.lower()
    elif model_name.startswith("zroleplay-imagetag"):
        worker_group = model_name.lower()
    elif model_name.startswith("zroleplay-paralang"):
        worker_group = model_name.lower()
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay-thinking"):
        worker_group = model_name.lower()
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        if user_scenario is not None and user_scenario.strip() != "":
            # 如果 user_scenario 中包含 @，则认为 user_scenario 是完整的 worker_group，否则需要拼接
            if user_scenario.count("@") != 0:
                worker_group = user_scenario
            else:
                worker_group = model_name + "@" + user_scenario
        else:
            worker_group = model_name
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay-score"):
        worker_group = model_name.lower()
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay-summary"):
        model_name = model_name.lower()
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        if user_scenario is not None and user_scenario.strip() != "":
            # 如果 user_scenario 中包含 @，则认为 user_scenario 是完整的 worker_group，否则需要拼接
            if user_scenario.count("@") != 0:
                worker_group = user_scenario
            else:
                worker_group = model_name + "@" + user_scenario
        else:
            worker_group = model_name
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay-embedding"):
        worker_group = model_name.lower()
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("zroleplay"):
        worker_group = x_zrole_user_group.lower() if x_zrole_user_group else None
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        request.sticky_session_id = generate_session_id_zrole(request=request)
    elif model_name.startswith("crushie"):
        worker_group = model_name.lower()
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        if user_scenario is not None and user_scenario.strip() != "":
            # 如果 user_scenario 中包含 @，则认为 user_scenario 是完整的 worker_group，否则需要拼接
            if user_scenario.count("@") != 0:
                worker_group = user_scenario
            else:
                worker_group = model_name + "@" + user_scenario
        else:
            worker_group = model_name
        # TODO: initialize crushie worker group & sticky session id
    elif model_name.startswith("pooca"):
        worker_group = model_name.lower()
        user_scenario = x_zrole_user_group.lower() if x_zrole_user_group else None
        if user_scenario is not None and user_scenario.strip() != "":
            # 如果 user_scenario 中包含 @，则认为 user_scenario 是完整的 worker_group，否则需要拼接
            if user_scenario.count("@") != 0:
                worker_group = user_scenario
            else:
                worker_group = model_name + "@" + user_scenario
        else:
            worker_group = model_name
    else:
        raise ValueError(f"invalid model name: {model_name}")

    worker_addr = await get_worker_address(model_name, worker_group, request.sticky_session_id, http_request=http_request)

    # REFACTOR 1 END

    error_check_ret = await check_rate_limit(worker_group, worker_addr)
    if error_check_ret is not None:
        logger.warn(f"hit rate_limit, worker_group: {worker_group}, worker_addr: {worker_addr}, {error_check_ret.body}")
        return error_check_ret


    # TODO REFACTOR zlm-vl-v related codes
    should_forward = should_forward_to_openai_compatible(model_name)
    if "zlm-vl-v" in model_name or should_forward:
        logger.info(f"forward request to worker: {worker_addr}, model: {model_name}, group: {worker_group}, should_forward_to_openai_compatible: {should_forward}")
        payload = {
            "model": model_name,
            "prompt": request.prompt,
            "temperature": request.temperature,
            "top_p": request.top_p,
            "frequency_penalty": request.frequency_penalty,
            "presence_penalty": request.presence_penalty,
            "max_tokens": request.max_tokens,
            "logprobs": request.logprobs,
            "stream": request.stream,
            "ignore_eos": request.ignore_eos,
            "adapter_name": request.adapter_name,
            "seed": request.seed
        }

        if request.min_tokens is not None:
            payload["min_tokens"] = request.min_tokens

        request_headers = {
            "User-Agent": "OpenAI API Server",
            "x-request-id": get_request_id(),
            "x_bd_logid": get_log_id(),
            "tracecode": get_trace_code(),
            "Uber-Trace-Id": get_uber_trace_id(),
        }
        if get_stress_flag():
            request_headers["X-Zyb-Ctx-Stress-Flag"] = get_stress_flag()
        worker_addr = worker_addr + "/v1/completions"

        if request.stream:
            generator = stream_generator(
                request_model_name=request_model_name,
                payload=payload,
                headers=request_headers,
                worker_group=worker_group,
                worker_addr=worker_addr,
                request=request,
                chat_mode=False,
                user_scenario=user_scenario,
                x_app_id=x_app_id,
                x_task_id=x_task_id
            )
            return StreamingResponse(generator, media_type="text/event-stream")

        # Nonstream mode
        return await nonstream_generator(
            request_model_name=request_model_name,
            payload=payload,
            headers=request_headers,
            worker_group=worker_group,
            worker_addr=worker_addr,
            request=request,
            chat_mode=False,
            user_scenario=user_scenario,
            x_app_id=x_app_id,
            x_task_id=x_task_id
        )

    for text in request.prompt:
        error_check_ret = await check_length(
            request, text, request.max_tokens, worker_addr
        )
        if error_check_ret is not None:
            logger.warn(f"invalid length, {error_check_ret.body}")
            return error_check_ret

    if request.stream:
        generator = generate_completion_stream_generator(
            request_model_name=request_model_name,
            request=request,
            n=request.n,
            worker_group=worker_group,
            worker_addr=worker_addr,
            user_scenario=user_scenario,
            x_app_id=x_app_id,
            x_task_id=x_task_id
        )
        return StreamingResponse(generator, media_type="text/event-stream")
    else:
        text_completions = []
        for text in request.prompt:
            gen_params = await get_gen_params(
                request.model,
                worker_addr,
                text,
                temperature=request.temperature,
                top_p=request.top_p,
                min_tokens=request.min_tokens,
                max_tokens=request.max_tokens,
                echo=request.echo,
                logprobs=request.logprobs,
                stream=request.stream,
                stop=request.stop,
                repetition_penalty=request.repetition_penalty,
                len_penalty=request.len_penalty,
                presence_penalty=request.presence_penalty,
                frequency_penalty=request.frequency_penalty,
                adapter_name=request.adapter_name,
                ignore_eos=request.ignore_eos,
            )
            for i in range(request.n):
                content = asyncio.create_task(
                    generate_completion(
                        request_model_name=request_model_name,
                        payload=gen_params,
                        worker_addr=worker_addr,
                        x_app_id=x_app_id,
                        user_scenario=user_scenario,
                    )
                )
                text_completions.append(content)

        try:
            all_tasks = await asyncio.gather(*text_completions)
        except Exception as exc:
            logger.error(f"internal error, {str(exc)}", exc_info=exc)
            return create_error_response(ErrorCode.INTERNAL_ERROR, str(exc))

        choices = []
        usage = UsageInfo()
        for i, content in enumerate(all_tasks):
            # logger.info(f"content: {content}")
            if content["error_code"] != 0:
                logger.error(f"generate_completion fail, "
                             f"error_code: {content['error_code']}, "
                             f"text: {content['text']}")
                return create_error_response(content["error_code"], content["text"])
            choices.append(
                CompletionResponseChoice(
                    index=i,
                    text=content["text"].strip(),
                    logprobs=content.get("logprobs", None),
                    finish_reason=content.get("finish_reason", "stop"),
                )
            )
            task_usage = UsageInfo.parse_obj(content["usage"])
            usage = accumulate_usage(usage, task_usage)


            infer_pod_name = content.get("pod_name", '')
            model_version = content.get("model_version", 'unknown')
            first_cost = round(content["usage"].get("first_cost"), 2)
            total_cost = round(content["usage"].get("cost"), 2)
            prompt_tokens = content["usage"].get("prompt_tokens")
            output_completion_tokens = content["usage"].get("completion_tokens")
            output_total_tokens = content["usage"].get("total_tokens")
            cache_hit_ratio = content["usage"].get("cache_hit_ratio")
            output_prompt = content["text"].strip()

            completion_throughput = round(output_completion_tokens / total_cost, 2)
            uda_data = json.dumps({
                "first_cost": first_cost,
                "total_cost": total_cost,
                "request": request.dict(),
                "input_prompt": gen_params["prompt"],
                "output_completion": output_prompt,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": output_completion_tokens,
                "total_tokens": output_total_tokens,
                "completion_throughput": completion_throughput,
                "cache_hit_ratio": cache_hit_ratio,
                "worker_addr": worker_addr,
                "model_version": model_version,
                "user_scenario": user_scenario,
                "adapter_name": gen_params["adapter_name"],
                "app_id": x_app_id,
                "task_id": x_task_id,
                "infer_pod": infer_pod_name,
            })
            logger.info(uda_data, extra={'uda': True})
            await set_worker_completion_throughput(
                worker_group=worker_group,
                worker_addr=worker_addr,
                completion_throughput=completion_throughput,
            )

        return CompletionResponse(
            model=request.model, adapter_name=gen_params["adapter_name"],
            choices=choices, usage=UsageInfo.parse_obj(usage)
        )

@api_stream_generator_exception_handler(logger)
async def generate_completion_stream_generator(
    request_model_name: str,
    request: CompletionRequest,
    n: int,
    worker_group: str,
    worker_addr: str,
    user_scenario: str = None,
    x_app_id: str = None,
    x_task_id: str = None
):
    assert request_model_name is not None and request_model_name != ""

    model_name = request.model
    id = f"cmpl-{shortuuid.random()}"
    finish_stream_events = []
    for text in request.prompt:
        for i in range(n):
            first_cost = 0
            total_cost = 0

            previous_text = ""
            output_completion = ""
            previous_logprobs_idx = 0
            gen_params = await get_gen_params(
                request.model,
                worker_addr,
                text,
                temperature=request.temperature,
                top_p=request.top_p,
                min_tokens=request.min_tokens,
                max_tokens=request.max_tokens,
                echo=request.echo,
                logprobs=request.logprobs,
                stream=request.stream,
                stop=request.stop,
                repetition_penalty=request.repetition_penalty,
                len_penalty=request.len_penalty,
                presence_penalty=request.presence_penalty,
                frequency_penalty=request.frequency_penalty,
                adapter_name=request.adapter_name,
                ignore_eos=request.ignore_eos,
            )
            infer_pod_name = ""
            model_version = 'unknown'
            cache_hit_ratio = 0.0
            start_time = time.time()
            async for content in api_call_worker_generate_stream(gen_params, worker_addr):
                if first_cost == 0:
                    first_cost = round(time.time() - start_time, 2)
                total_cost = round(time.time() - start_time, 2)
                if content["error_code"] != 0:
                    err = ErrorResponse(code=content["error_code"], message=content["text"])
                    yield f"data: {json.dumps(err.dict(), ensure_ascii=False)}\n\n"
                    yield "data: [DONE]\n\n"
                    infer_api_metrics.log_error_request({
                        "is_stress": get_is_stress(), "status_code": content["error_code"]
                    })
                    return
                decoded_unicode = content["text"].replace("\ufffd", "").strip()
                delta_text = decoded_unicode[len(previous_text) :]
                previous_text = decoded_unicode

                # 由于worker生成的text有缓冲，所以这里返回的token_ids和text不匹配，所以使用临时值保证所有token均返回
                next_previous_logprobs_idx = previous_logprobs_idx
                logprobs = None
                if (ctx_logprobs := content.get("logprobs", None)):
                    logprobs = {}
                    for k, v in ctx_logprobs.items():
                        logprobs[k] = v[previous_logprobs_idx:]
                        next_previous_logprobs_idx = len(v)

                # todo: index is not apparent
                choice_data = CompletionResponseStreamChoice(
                    index=i,
                    text=delta_text,
                    logprobs=logprobs,
                    finish_reason=content.get("finish_reason", None),
                )
                infer_pod_name = content.get("pod_name", '')
                model_version = content.get("model_version", 'unknown')

                prompt_tokens = content["usage"].get("prompt_tokens")
                completion_tokens = content["usage"].get("completion_tokens")
                cache_hit_ratio = content["usage"].get("cache_hit_ratio")
                total_tokens = content["usage"].get("total_tokens")
                chunk = CompletionStreamResponse(
                    id=id,
                    object="text_completion",
                    choices=[choice_data],
                    model=model_name,
                    adapter_name=request.adapter_name,
                    usage=UsageInfo(),
                )
                if is_chunk_contain_usage(request.stream_options, content.get("finish_reason", None)):
                    chunk.usage = UsageInfo(
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_tokens=total_tokens
                    )

                if delta_text != None:
                    output_completion = output_completion + delta_text

                if len(delta_text) == 0:
                    if content.get("finish_reason", None) is not None:
                        finish_stream_events.append(chunk)
                    continue
                previous_logprobs_idx = next_previous_logprobs_idx
                yield f"data: {json.dumps(chunk.model_dump(exclude_unset=True), ensure_ascii=False)}\n\n"

            completion_throughput = round(completion_tokens / total_cost, 2)
            uda_data = json.dumps({
                "first_cost": first_cost,
                "total_cost": total_cost,
                "request": request.dict(),
                "input_prompt": gen_params["prompt"],
                "output_completion": output_completion,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "completion_throughput": completion_throughput,
                "cache_hit_ratio": cache_hit_ratio,
                "worker_addr": worker_addr,
                "model_version": model_version,
                "user_scenario": user_scenario,
                "adapter_name": request.adapter_name,
                "app_id": x_app_id,
                "task_id": x_task_id,
                "infer_pod": infer_pod_name,
            })
            logger.info(uda_data, extra={'uda': True})
            stats = Stats(first_cost, total_cost, prompt_tokens, completion_tokens)
            infer_api_metrics.log_prometheus(
                stats,
                {
                    "model_name": model_version,
                    "adapter_name": gen_params["adapter_name"],
                    "app_id": x_app_id,
                    "user_scenario": user_scenario,
                    "is_stress": get_is_stress(),
                    "request_model_name": request_model_name
                }
            )
            await set_worker_completion_throughput(
                worker_group=worker_group,
                worker_addr=worker_addr,
                completion_throughput=completion_throughput,
            )

    # There is not "content" field in the last delta message, so exclude_none to exclude field "content".
    finish_stream_events = repackage_finish_stream_events(finish_stream_events, stream_options=request.stream_options)
    for finish_chunk in finish_stream_events:
        yield f"data: {json.dumps(finish_chunk.model_dump(exclude_none=True), ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


async def api_call_worker_generate_stream(
        payload: Dict[str, Any],
        worker_addr: str,
        headers: Optional[Dict[str, str]] = None
):
    start_time = time.time()
    ts = time.time()

    request_headers = {
            "User-Agent": "OpenAI API Server",
            "x-request-id": get_request_id(),
            "x_bd_logid": get_log_id(),
            "tracecode": get_trace_code(),
            "Uber-Trace-Id": get_uber_trace_id()
            }
    if get_stress_flag():
        request_headers["X-Zyb-Ctx-Stress-Flag"] = get_stress_flag()
    if headers:
        request_headers.update(headers)

    # httpx use keepalive_timeout=0 -> infinity in our base code,
    # while in aiohttp, default=15
    delimiter = b"\0"
    # tcp_connector = aiohttp.TCPConnector(limit=200, keepalive_timeout=15)
    generate_timeout = aiohttp.ClientTimeout(total=WORKER_API_TIMEOUT)
    async with aiohttp.ClientSession(
            connector=get_tcp_connector(),
            timeout=generate_timeout,
            connector_owner=False,
    ) as session:
        async with session.post(
                worker_addr + "/worker_generate_stream",
                json=payload,
                headers=request_headers,
            ) as response:
            content_type = response.headers.get('content-type')
            logging.debug(f"worker_generate_stream response, content type: {content_type}")

            if response.status == 200:
                if content_type and str.lower(content_type) == 'application/x-ndjson':
                    # See https://docs.aiohttp.org/en/stable/streams.html#asynchronous-iteration-support
                    async for line in response.content:
                        total_cost = time.time() - start_time
                        if time.time() - ts >= 5:
                            logging.warning(f"generate_completion_stream longer than expected, "
                                            f"cost: {round(time.time() - ts, 4)} sec, "
                                            f"total: {round(total_cost, 4)} sec")
                        ts = time.time()
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                            yield data
                        except Exception as exc:
                            logging.error(f"generate_completion_stream json decode failed, "
                                          f"error: {str(exc)}, "
                                          f"content: {base64.b64encode(line)}",
                                          exc_info=exc)
                            raise exc
                else:
                    async for chunk_bytes, _ in response.content.iter_chunks():
                        total_cost = time.time() - start_time
                        if time.time() - ts >= 5:
                            logging.warning(f"generate_completion_stream longer than expected, "
                                            f"cost: {round(time.time() - ts, 4)} sec, "
                                            f"total: {round(total_cost, 4)} sec")
                        ts = time.time()

                        chunk_bytes = chunk_bytes.strip()
                        if not chunk_bytes:
                            continue

                        for chunk in chunk_bytes.split(delimiter):
                            if not chunk:
                                continue
                            try:
                                data = json.loads(chunk.decode("utf-8"))
                                yield data
                            except Exception as exc:
                                logging.error(f"generate_completion_stream json decode failed, "
                                              f"error: {str(exc)}, "
                                              f"content: {base64.b64encode(chunk)}",
                                              exc_info=exc)
                                raise exc
            else:
                #业务的流式请求理论不会到这个处理逻辑
                logging.warning(f"worker_generate_stream response status {response.status}, "
                                f"response: {response}")
                raise Exception(f"worker_generate_stream response status {response.status}, "
                                f"response: {response}")


async def generate_completion(
    request_model_name: str,
    payload: Dict[str, Any],
    worker_addr: str,
    x_app_id: str = None,
    user_scenario: str = None
):
    assert request_model_name is not None and request_model_name != ""

    start_time = time.time()
    first_cost = 0
    total_cost = 0
    completion = None
    async for content in api_call_worker_generate_stream(payload, worker_addr):
        if first_cost == 0:
            first_cost = round(time.time() - start_time, 2)
        total_cost = round(time.time() - start_time, 2)
        completion = content

    if completion is not None and completion["error_code"] == 0:
        model_version = completion.get("model_version", 'unknown')
        prompt_tokens = completion["usage"].get("prompt_tokens")
        completion_tokens = completion["usage"].get("completion_tokens")
        stats = Stats(first_cost, total_cost, prompt_tokens, completion_tokens)
        infer_api_metrics.log_prometheus(
            stats,
            {
                "model_name": model_version,
                "adapter_name": payload["adapter_name"],
                "app_id": x_app_id,
                "user_scenario": user_scenario,
                "is_stress": get_is_stress(),
                "request_model_name": request_model_name
            }
        )
    return completion

@typing_extensions.deprecated('The `nonstream_generator` method is to be deprecated, use `handle_common_openai_http_request` instead', category=None)
async def nonstream_generator(
    request_model_name: str,
    payload: Dict[str, Any],
    headers: Dict[str, Any],
    worker_group: str,
    worker_addr: str,
    request: ChatCompletionRequest,
    chat_mode: bool,
    user_scenario: str = None,
    x_app_id: str = None,
    x_task_id: str = None,
) -> Union[ChatCompletionResponse, CompletionResponse, ErrorResponse]:
    assert request_model_name is not None and request_model_name != ""

    payload["n"] = request.n
    first_cost = 0.0
    total_cost = 0.0
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    infer_pod_name = ""
    model_version = "unknown"
    generated_text = ""

    # tcp_connector = aiohttp.TCPConnector(limit=200, keepalive_timeout=15)
    generate_timeout = aiohttp.ClientTimeout(total=WORKER_API_TIMEOUT)
    async with aiohttp.ClientSession(
            connector=get_tcp_connector(),
            timeout=generate_timeout,
            connector_owner=False,
        ) as session:

        try:
            st = time.time()
            async with session.post(
                    url=worker_addr, json=payload, headers=headers,
                ) as response:

                if response.status != 200:
                    logger.error(f"worker response with status code: {response.status}, "
                                 f"error_msg: {await response.text()}")
                    err = ErrorResponse(
                        code=response.status, message="worker request error"
                    )
                    infer_api_metrics.log_error_request({"is_stress": get_is_stress(), "status_code": response.status})
                    return err
                data = await response.json()
                infer_pod_name = data.get("pod_name", '')
                model_version = data["model"]
                #pod 转发过来的底层模型名
                served_model = response.headers.get(X_SERVED_MODEL_HEADER_NAME)
                if served_model:
                    model_version = served_model
                    data["model"] = served_model
                prompt_tokens = data["usage"]["prompt_tokens"]  # TODO: (fix)这里n>1时只返回一个usage信息
                total_tokens = data["usage"]["total_tokens"]    # 会导致实时吞吐数据偏低
                completion_tokens = data["usage"]["completion_tokens"]
                if chat_mode:
                    generated_text = [
                        choice["message"]["content"] for choice in data["choices"]]
                    tool_call_text = [
                        json.dumps(choice['message']['tool_calls'], ensure_ascii=False)
                        for choice in data["choices"] if "tool_calls" in choice["message"] and choice["message"]["tool_calls"]
                    ]
                    resp = ChatCompletionResponse(
                        id=data["id"],
                        created=data["created"],
                        model=data["model"],
                        choices=data["choices"],
                        adapter_name=request.adapter_name,
                        usage=data["usage"],
                    )
                else:
                    generated_text = [
                        choice["text"] for choice in data["choices"]]
                    tool_call_text = []
                    resp = CompletionResponse(
                        id=data["id"],
                        created=data["created"],
                        model=data["model"],
                        adapter_name=request.adapter_name,
                        choices=data["choices"],
                        usage=data["usage"],
                    )

                total_cost = time.time() - st

        except Exception as exc:
            logging.error(f"nonstream_generator failed, error: {str(exc)}, ",
                          exc_info=exc)
            raise exc

    completion_throughput = round(completion_tokens / total_cost, 2)
    uda_data = json.dumps({
        "first_cost": first_cost,
        "total_cost": total_cost,
        "request": request.dict(),
        "output_completion": generated_text,
        "tool_call_completion": tool_call_text,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "completion_throughput": completion_throughput,
        "worker_addr": worker_addr,
        "model_version": model_version,
        "user_scenario": user_scenario,
        "app_id": x_app_id,
        "task_id": x_task_id,
        "infer_pod": infer_pod_name,
    })
    logger.info(uda_data, extra={'uda': True})
    stats = Stats(first_cost, total_cost, prompt_tokens, completion_tokens)
    infer_api_metrics.log_prometheus(
        stats,
        {
            "model_name": model_version,
            "adapter_name": "unknown",
            "app_id": x_app_id,
            "user_scenario": user_scenario,
            "is_stress": get_is_stress(),
            "request_model_name": request_model_name
        }
    )
    await set_worker_completion_throughput(
        worker_group=worker_group,
        worker_addr=worker_addr,
        completion_throughput=completion_throughput,
    )
    return resp


@typing_extensions.deprecated('The `stream_generator` method is to be deprecated, use `handle_common_openai_http_request` instead', category=None)
@api_stream_generator_exception_handler(logger)
async def stream_generator(
    request_model_name: str,
    payload: Dict[str, Any],
    headers: Dict[str, Any],
    worker_group: str,
    worker_addr: str,
    request: ChatCompletionRequest,
    chat_mode: bool,
    user_scenario: str = None,
    x_app_id: str = None,
    x_task_id: str = None,
) -> AsyncGenerator[Any, Any]:
    assert request_model_name is not None and request_model_name != ""

    assert request.stream is True
    payload["stream_options"] = {"include_usage": True}
    payload["n"] = 1
    adapter_name = request.adapter_name
    for i in range(request.n):  # Stream模式暂时不支持传n到vllm, 否则日志形式和线上不一致
        first_cost = 0.0
        total_cost = 0.0
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0
        infer_pod_name = ""
        model_version = "unknown"
        generated_text = ""
        tool_call_text = ""

        # tcp_connector = aiohttp.TCPConnector(limit=200, keepalive_timeout=15)
        generate_timeout = aiohttp.ClientTimeout(total=WORKER_API_TIMEOUT)
        async with aiohttp.ClientSession(
                connector=get_tcp_connector(),
                timeout=generate_timeout,
                connector_owner=False,
            ) as session:
            try:
                st = time.time()
                last_chunk_time = st
                async with session.post(
                        url=worker_addr, json=payload, headers=headers,
                    ) as response:

                    if response.status != 200:
                        err = ErrorResponse(
                            code=response.status, message=await response.text()
                        )
                        yield f"data: {json.dumps(err.dict(), ensure_ascii=False)}\n\n"
                        yield "data: [DONE]\n\n"
                        infer_api_metrics.log_error_request({
                            "is_stress": get_is_stress(), "status_code": response.status,
                        })
                        return

                    #pod 转发过来的底层模型名
                    served_model = response.headers.get(X_SERVED_MODEL_HEADER_NAME)
                    first_chunk_received = False
                    async for line in response.content:
                        if time.time() - last_chunk_time >= 5:
                            logging.warning(f"stream_generator chunk longer than expected, "
                                            f"cost: {round(time.time() - last_chunk_time, 4)} sec, "
                                            f"total: {round(time.time() - st, 4)} sec")
                        last_chunk_time = time.time()
                        chunk_bytes = line.strip()
                        if not chunk_bytes:
                            continue

                        chunk = chunk_bytes.decode("utf-8").removeprefix(
                            "data: ")
                        usage_info = False
                        if chunk != "[DONE]":
                            data = json.loads(chunk)
                            infer_pod_name = data.get("pod_name", '')
                            model_version = data["model"]
                            if served_model:
                                model_version = served_model
                                data["model"] = served_model
                            if len(data["choices"]) == 0:
                                # Usage info
                                usage_info = True
                                prompt_tokens = data["usage"]["prompt_tokens"]
                                total_tokens = data["usage"]["total_tokens"]
                                completion_tokens = data["usage"]["completion_tokens"]
                            else:
                                # NOTE if send n to vllm, need to handle num(chioces) = n here
                                if chat_mode:
                                    generated_text += data["choices"][0]["delta"].get("content", "") or ""  # 注意这里在tools场景下，可能没有 content这个字段，或者值为None/null
                                    tool_calls = data["choices"][0]["delta"].get("tool_calls", [])
                                    if tool_calls: #只有多轮对话支持 tool-calls
                                        tool_call_text += json.dumps(tool_calls, ensure_ascii=False)
                                else:
                                    generated_text += data["choices"][0]["text"]
                                if not first_chunk_received and generated_text:
                                    first_chunk_received = True
                                    first_cost = time.time() - st
                            if adapter_name:
                                data["adapter_name"] = adapter_name
                            if not usage_info:
                                finish_reason = data["choices"][0]["finish_reason"]
                                if finish_reason is not None:
                                    stop_reason = data["choices"][0]["stop_reason"]
                                    data["choices"][0]["finish_reason"] = None
                                    data["choices"][0]["stop_reason"] = None
                                    yield f"data: {json.dumps(data)}\n\n"

                                    data["choices"][0]["delta"] = {}
                                    data["choices"][0]["finish_reason"] = finish_reason
                                    data["choices"][0]["stop_reason"] = stop_reason
                                yield f"data: {json.dumps(data)}\n\n"
                        else:
                            yield f"data: [DONE]\n\n"
                    total_cost = time.time() - st

            except Exception as exc:
                logging.error(f"stream_generator failed, error: {str(exc)}, ",
                              exc_info=exc)
                raise exc

        completion_throughput = round(completion_tokens / total_cost, 2)
        uda_data = json.dumps({
            "first_cost": first_cost,
            "total_cost": total_cost,
            "request": request.dict(),
            "output_completion": generated_text,
            "tool_call_completion": tool_call_text,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "completion_throughput": completion_throughput,
            "worker_addr": worker_addr,
            "model_version": model_version,
            "user_scenario": user_scenario,
            "adapter_name": adapter_name,
            "app_id": x_app_id,
            "task_id": x_task_id,
            "infer_pod": infer_pod_name,
        })
        logger.info(uda_data, extra={'uda': True})
        stats = Stats(first_cost, total_cost, prompt_tokens, completion_tokens)
        infer_api_metrics.log_prometheus(
            stats,
            {
                "model_name": model_version,
                "adapter_name": adapter_name if adapter_name else "unknown",
                "app_id": x_app_id,
                "user_scenario": user_scenario,
                "is_stress": get_is_stress(),
                "request_model_name": request_model_name
            }
        )
        await set_worker_completion_throughput(
            worker_group=worker_group,
            worker_addr=worker_addr,
            completion_throughput=completion_throughput,
        )

@app.post("/v1/embeddings", dependencies=[Depends(check_api_key)])
@app.post("/v1/engines/{model_name}/embeddings", dependencies=[Depends(check_api_key)])
async def create_embeddings(request: EmbeddingsRequest, model_name: str = None):
    """Creates embeddings for the text"""
    if request.model is None:
        request.model = model_name
    error_check_ret = await check_model(request)
    if error_check_ret is not None:
        return error_check_ret

    request.input = process_input(request.model, request.input)

    data = []
    token_num = 0
    batch_size = WORKER_API_EMBEDDING_BATCH_SIZE
    batches = [
        request.input[i : min(i + batch_size, len(request.input))]
        for i in range(0, len(request.input), batch_size)
    ]
    for num_batch, batch in enumerate(batches):
        payload = {
            "model": request.model,
            "input": batch,
        }
        embedding = await get_embedding(payload)
        if "error_code" in embedding and embedding["error_code"] != 0:
            return create_error_response(embedding["error_code"], embedding["text"])
        data += [
            {
                "object": "embedding",
                "embedding": emb,
                "index": num_batch * batch_size + i,
            }
            for i, emb in enumerate(embedding["embedding"])
        ]
        token_num += embedding["token_num"]
    return EmbeddingsResponse(
        data=data,
        model=request.model,
        usage=UsageInfo(
            prompt_tokens=token_num,
            total_tokens=token_num,
            completion_tokens=None,
        ),
    ).dict(exclude_none=True)


async def get_embedding(payload: Dict[str, Any]):
    controller_address = app_settings.controller_address
    model_name = payload["model"]
    async with AsyncClientWithRequestId() as client:
        worker_addr = await get_worker_address(model_name, client)

        response = await client.post(
            worker_addr + "/worker_get_embeddings",
            headers=request_headers_default,
            json=payload,
            timeout=WORKER_API_TIMEOUT,
        )
        embedding = response.json()
        return embedding

def convert_model_name(model: str, adapter: Union[str, None]):
    model_name = model
    adapter_name = adapter
    if model.count('#') > 1: #超过1个#认为异常case，不符合约定语法，直接返回
        logger.warning(f"[convert_model_name] unable convert model_adapter, unexcepted model: {model} adapter: {adapter}")
        return model_name, adapter_name
    if model.count('/') > 1: # 超过1个/可以正常处理，但超出预期，打印日志收集一下
        logger.warning(f"[convert_model_name] beyond expect model: {model} adpater: {adapter}")

    model_fields = model.split('/')
    if len(model_fields) >= 1: # 分割后至少需要一个分片才处理，否则直接返回初始model与adpater
        model_names = model_fields[0].split("#")
        if len(model_names) == 2:
            model_name = model_names[0]
            adapter_name = model_names[1]
        else:
            model_name = model_names[0]

        if len(model_fields) >= 2: # 剩余部分按照重新拼回model-name，否则不处理
            model_name += f"/{'/'.join(model_fields[1:])}"
        else:
            pass

    return model_name, adapter_name

def convert_stream_options(stream_options: StreamOptions, model_name):
    if stream_options is not None:
        return stream_options
    model_name = model_name.lower()
    if model_name.startswith("zroleplay"):
        return StreamOptions(include_usage=False, continuous_usage_stats=False)
    return StreamOptions(include_usage=True, continuous_usage_stats=True)

def is_chunk_contain_usage(stream_options: StreamOptions, finish_reason):
    # 以下三种情况chunk携带usage
    # 如果没有stream_options，可能存在某些处理不当，没有传入，按老逻辑有usage处理
    # 如果include_usage和continuous_usage_stats都是True，返回
    # 如果finish_reason不为None，说明流结束，返回usage，由外层repackage_finish_stream_events判断如何返回usage
    return stream_options is None or \
        (stream_options.include_usage and stream_options.continuous_usage_stats) or \
        finish_reason is not None

def repackage_finish_stream_events(finish_stream_events: list[ChatCompletionStreamResponse], stream_options: StreamOptions):
    if len(finish_stream_events) == 0 or stream_options is None or (stream_options.include_usage and stream_options.continuous_usage_stats):
        return finish_stream_events
    repackage_events = []
    cumulative_usage = UsageInfo() # 参考openai，由于没有choices的idx，所以返回usage的累积
    for finish_chunk in finish_stream_events:
        usage = finish_chunk.usage
        finish_chunk.usage = None
        repackage_events.append(finish_chunk)
        if stream_options.include_usage:
            cumulative_usage.completion_tokens += usage.completion_tokens
            cumulative_usage.prompt_tokens += usage.prompt_tokens
            cumulative_usage.total_tokens += usage.total_tokens
    if stream_options.include_usage:
        repackage_events.append(ChatCompletionStreamResponse(
            id=finish_stream_events[0].id, choices=[], model=finish_stream_events[0].model,
            adapter_name = finish_stream_events[0].adapter_name, usage=cumulative_usage
        ))
    return repackage_events


def check_stream_content(content):
    if not isinstance(content, dict):
        return ErrorResponse(code=ErrorCode.INVALID_STREAM_CONTENT, message="steam content is unexcepted")
    if (code := content.get("error_code", None)) is None:
        return ErrorResponse(code=ErrorCode.INVALID_STREAM_CONTENT, message=content.get("text", ""))
    elif code != 0:
        return ErrorResponse(code=code, message=content.get("text", ""))


def accumulate_usage(usage: UsageInfo, task_usage: UsageInfo):
    usage.total_tokens += task_usage.total_tokens if task_usage.total_tokens else 0
    usage.prompt_tokens += task_usage.prompt_tokens if task_usage.prompt_tokens else 0
    usage.completion_tokens += task_usage.completion_tokens if task_usage.completion_tokens else 0
    if usage.prompt_tokens_details:
        usage.prompt_tokens_details.cached_tokens += task_usage.prompt_tokens_details.cached_tokens if task_usage.prompt_tokens_details else 0
    else:
        usage.prompt_tokens_details = task_usage.prompt_tokens_details
    return usage


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="FastChat ChatGPT-Compatible RESTful API server."
    )
    parser.add_argument("--host", type=str, default="localhost", help="host name")
    parser.add_argument("--port", type=int, default=8000, help="port number")
    parser.add_argument(
        "--controller-address", type=str, default="http://localhost:21001"
    )
    parser.add_argument(
        "--worker-address", type=str, default="", help="model worker address, like http://localhost:31001"
    )
    parser.add_argument(
        "--allow-credentials", action="store_true", help="allow credentials"
    )
    parser.add_argument(
        "--allowed-origins", type=json.loads, default=["*"], help="allowed origins"
    )
    parser.add_argument(
        "--allowed-methods", type=json.loads, default=["*"], help="allowed methods"
    )
    parser.add_argument(
        "--allowed-headers", type=json.loads, default=["*"], help="allowed headers"
    )
    parser.add_argument(
        "--api-keys",
        type=lambda s: s.split(","),
        help="Optional list of comma separated API keys",
    )
    args = parser.parse_args()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=args.allowed_origins,
        allow_credentials=args.allow_credentials,
        allow_methods=args.allowed_methods,
        allow_headers=args.allowed_headers,
    )
    app_settings.controller_address = args.controller_address
    app_settings.api_keys = args.api_keys
    app_settings.worker_address = args.worker_address

    logger.info(f"args: {args}")

    uvicorn.run(app, host=args.host, port=args.port, log_level="info", log_config=LOGGING_CONFIG, timeout_keep_alive=0)
