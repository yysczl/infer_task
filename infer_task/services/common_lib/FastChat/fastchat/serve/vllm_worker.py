"""
A model worker that executes the model based on vLLM.

See documentations at docs/vllm_integration.md
"""

import argparse
import asyncio
import gc
import importlib
import json
import logging
import os
import re
import signal
import socket
import sys
import time
import traceback
import numpy as np
from argparse import Namespace
from contextlib import asynccontextmanager
from functools import partial
from http import HTTPStatus
from typing import AsyncIterator, Dict, List, Optional, Set, Any, Union
from fastchat.constants import X_SERVED_MODEL_HEADER_NAME

import uvicorn
import uvloop
from collections.abc import Iterable
import fastchat.reasoning
from fastapi import APIRouter, BackgroundTasks, FastAPI, HTTPException, Request, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (JSONResponse, PlainTextResponse,
                               StreamingResponse)
from fastchat.reasoning.reasoning_parsers import get_reasoning_parser_factory, use_custom_method, is_seed_oss_reasoning_parser
from fastchat.serve.metrics import Metrics, Stats
from fastchat.serve.model_worker import BaseModelWorker, worker_id
from fastchat.custom_decorator import generate_stream_exception_handler
from fastchat.utils import get_context_length, limit_concurrency
from fastchat.serve.utils import truncate_long_base64_url, validate_and_parse_lora_config
from fastchat.serve.openai.protocol import KeywordsResponse, KeywordsRequest
from vllm.entrypoints.openai.serving_models import LoRAModulePath
from fastchat.serve.openai.engine_type import EngineType
from fastchat.serve.auxiliary_model import TrackedSourceFields, FieldSource
from packaging import version
from prometheus_client import make_asgi_app
from prometheus_client.exposition import generate_latest
from prometheus_client.registry import REGISTRY, CollectorRegistry
from starlette.datastructures import State
from starlette.routing import Mount
from transformers import AutoTokenizer
from typing_extensions import assert_never

from pylib.fastapi import (MetricsMiddleWare, RequestIdContextMiddleware,
                           default_exception_handler, get_is_stress,
                           get_request_id, get_stress_flag, get_uber_trace_id)
from pylib.zlog.logger import LOGGING_CONFIG, build_logger
from vllm import AsyncLLMEngine
from vllm.config import ModelConfig
from vllm.engine.arg_utils import AsyncEngineArgs
from vllm.entrypoints.launcher import serve_http as vllm_serve_http
from vllm.entrypoints.logger import RequestLogger
from vllm.entrypoints.openai.api_server import (OpenAIServing,
                                                OpenAIServingTokenization,
                                                build_async_engine_client,
                                                create_server_socket)
from vllm.entrypoints.openai.api_server import \
    init_app_state as vllm_init_app_state
from vllm.entrypoints.openai.api_server import lifespan
from vllm.entrypoints.openai.cli_args import \
    make_arg_parser as vllm_make_arg_parser
from vllm.entrypoints.openai.cli_args import \
    validate_parsed_serve_args as vllm_validate_parsed_serve_args
from vllm.entrypoints.openai.protocol import ErrorResponse
from vllm.lora.request import LoRARequest
from vllm.outputs import (CompletionOutput, RequestOutput)
from vllm.sampling_params import SamplingParams
from vllm.pooling_params import PoolingParams
from vllm.usage.usage_lib import UsageContext
from vllm.utils import random_uuid
from vllm.version import __version__ as VLLM_VERSION

vllm_version = importlib.metadata.version("vllm")
logger = build_logger(module="infer_worker", logger_name="vllm_worker")

if version.parse(VLLM_VERSION) >= version.parse("v0.14.0"):
    from vllm.tool_parsers import ToolParserManager
    from vllm.utils.argparse_utils import FlexibleArgumentParser
else:
    from vllm.entrypoints.openai.tool_parsers import ToolParserManager
    from vllm.utils import FlexibleArgumentParser

enable_scoring_api = False
enable_classification = False
if version.parse(VLLM_VERSION) > version.parse("v0.8.0"):
    if version.parse(vllm_version) >= version.parse("v0.14.0"):
        # vllm 0.14.0 版本后Score相关服务位置调整
        from vllm.entrypoints.pooling.score.protocol import (ScoreRequest, ScoreResponse)
        from vllm.entrypoints.pooling.score.serving import ServingScores as OpenAIServingScores
    else:
        # vllm 0.8.0 版本后 OpenAIServingScores 改名为 ServingScores
        from vllm.entrypoints.openai.protocol import (ScoreRequest, ScoreResponse)
        from vllm.entrypoints.openai.serving_score import ServingScores as OpenAIServingScores
    from vllm.entrypoints.utils import with_cancellation
    from vllm.outputs import (PoolingOutput, PoolingRequestOutput)
    enable_scoring_api = True
else:
    logger.warning(f"VLLM version: {version.parse(vllm_version)} is not supported scoring API.")

try:
    if version.parse(vllm_version) >= version.parse("v0.14.0"):
        from vllm.entrypoints.openai.utils import validate_json_request
        from vllm.entrypoints.pooling.classify.protocol import (ClassificationRequest, ClassificationResponse)
        from vllm.entrypoints.pooling.classify.serving import ServingClassification as OpenAiServingClassification
    else:
        from vllm.entrypoints.openai.api_server import validate_json_request
        from vllm.entrypoints.openai.protocol import (ClassificationRequest, ClassificationResponse)
        from vllm.entrypoints.openai.serving_classification import ServingClassification as OpenAiServingClassification
    from fastchat.serve.openai.protocol import ChatClassificationRequest, ChatClassificationResponse
    from vllm.entrypoints.utils import with_cancellation
    enable_classification = True
except Exception as e:
    logger.warning(f"VLLM version: {version.parse(vllm_version)} is not supported classify API, error: {e}")


enable_chat_completion = False
try:
    from vllm.entrypoints.openai.protocol import (ChatCompletionRequest, ChatCompletionResponse)
    from vllm.entrypoints.openai.serving_chat import OpenAIServingChat as OpenAIServingChat
    enable_chat_completion = True
except Exception as e:
    logger.warning(f"VLLM version: {version.parse(vllm_version)} is not supported chat completion API, error: {e}")


enable_completion = False
try:
    from vllm.entrypoints.openai.protocol import (CompletionRequest, CompletionResponse)
    from vllm.entrypoints.openai.serving_completion import OpenAIServingCompletion as OpenAIServingCompletion
    enable_completion = True
except Exception as e:
    logger.warning(f"VLLM version: {version.parse(vllm_version)} is not supported completion API, error: {e}")

# TODO 目前keybert没有在线上使用了，后续可能是否可以删除
only_pooling_encode = os.environ.get("VLLM_WORKER_ONLY_SUPPORT_POOLING", "0") == "1" # 仅支持pooling的模型
if only_pooling_encode:
    from async_keybert.model import KeyBERT
vllm_support_cv = os.environ.get("VLLM_SUPPORT_CONTROL_VECTOR", "0") == "1"  # 自定义环境变量判断当前版本是否支持cv
if vllm_support_cv:
    from vllm.control_vectors.request import ControlVectorRequest

# vllm 0.6.2 版本后 AsyncEngineClient 改名为 EngineClient
IS_VLLM_V0_6_2 = version.parse(vllm_version) >= version.parse("v0.6.2")
logger.info(f"VLLM version: {version.parse(vllm_version)} vs {version.parse('v0.6.2')}")
if IS_VLLM_V0_6_2:
    from vllm.engine.protocol import EngineClient as EngineClient
else:
    from vllm.engine.protocol import AsyncEngineClient as EngineClient

TIMEOUT_KEEP_ALIVE = 5  # seconds


# _running_tasks: Set[asyncio.Task] = set()


# @asynccontextmanager
# async def _lifespan(app: FastAPI):
#     try:
#         if app.state.log_stats:
#             engine_client: EngineClient = app.state.engine_client

#             async def _force_log():
#                 while True:
#                     await asyncio.sleep(10.0)
#                     await engine_client.do_log_stats()

#             task = asyncio.create_task(_force_log())
#             _running_tasks.add(task)
#             task.add_done_callback(_running_tasks.remove)
#         else:
#             task = None

#         # Mark the startup heap as static so that it's ignored by GC.
#         # Reduces pause times of oldest generation collections.
#         gc.collect()
#         gc.freeze()
#         try:
#             yield
#         finally:
#             if task is not None:
#                 task.cancel()
#     finally:
#         # Ensure app state including engine ref is gc'd
#         del app.state


# app = FastAPI(lifespan=lifespan)

router = APIRouter()

# 获取 pod 名称
pod_name = os.getenv("POD_NAME", "")

# default_exception_handler(app)

# Add prometheus asgi middleware to route /metrics requests
# registry: CollectorRegistry = REGISTRY


# @router.get("/metrics")
# @router.get("/runtime-metrics")
# async def api_metrics(request: Request):
#     return PlainTextResponse(generate_latest(registry=registry))


class VLLMWorker(BaseModelWorker):
    def __init__(
        self,
        controller_addr: str,
        worker_addr: str,
        worker_id: str,
        model_path: str,
        model_names: List[str],
        limit_worker_concurrency: int,
        no_register: bool,
        llm_engine: AsyncLLMEngine,
        conv_template: str,
        multi_token_steps: int,
        enable_lora: bool,
        adapter_names: str,
        lora_paths: str,
        enable_reasoning: bool,
        reasoning_parser: str,
        enable_control_vector: bool,
        control_vector_config_path: str,
        metrics: Metrics,
        infer_params,
    ):
        super().__init__(
            controller_addr,
            worker_addr,
            worker_id,
            model_path,
            model_names,
            limit_worker_concurrency,
            conv_template,
        )

        logger.info(
            f"Loading the model {self.model_names} on worker {worker_id}, worker type: vLLM worker..."
        )
        self.metrics = metrics
        self.engine = llm_engine
        # self.tokenizer:AutoTokenizer = llm_engine.engine.tokenizer
        self.infer_params = infer_params
        # This is to support vllm >= 0.2.7 where TokenizerGroup was introduced
        # and llm_engine.engine.tokenizer was no longer a raw tokenizer
        # if hasattr(self.tokenizer, "tokenizer"):
            # self.tokenizer:AutoTokenizer = llm_engine.engine.tokenizer.tokenizer

        self.context_len = None

        self.multi_token_steps = multi_token_steps

        # 是否使用 tokenizer template
        self.tokenizer_enable_chat_template = bool(int(os.getenv("TOKENIZER_ENABLE_CHAT_TEMPLATE", 0)))
        self.tokenizer_add_generation_prompt = bool(int(os.getenv("TOKENIZER_ADD_GENERATION_PROMPT", 0)))

        if enable_lora and enable_control_vector:
            # 理论上可以同时使用，但需要vllm中判断模型替换层时，其他adapter是否做过处理（未实现），且当前没有测试过公用场景，所以不同时使用
            raise ValueError("LoRA and Control Vector not supported meanwhile")

        # lora configs
        self.enable_lora = enable_lora
        self.adapters: Dict[str, tuple] = {}
        if enable_lora:
            lora_config = validate_and_parse_lora_config(adapter_names, lora_paths, served_model)
            self.adapters = lora_config.adapters_dict_for_vllm_worker

        self.enable_reasoning = enable_reasoning
        self.reasoning_parser_factory = get_reasoning_parser_factory(reasoning_parser)
        if enable_reasoning and self.reasoning_parser_factory is None:
            raise ValueError(f"reasoning parser can not be found, reasoning_parser: {reasoning_parser}")

        self.enable_control_vector = enable_control_vector
        if enable_control_vector:
            try:
                with open(control_vector_config_path, 'r', encoding='utf-8') as f:
                    config_json = json.load(f)
                idx = 1
                for cv_config in config_json:
                    cv_name = cv_config.get('cv_name')
                    cv_file = cv_config.get('cv_data')
                    self.adapters[cv_name] = (idx, cv_file)
                    idx += 1
            except Exception as e:
                raise ValueError(f"control_vector_config_path: {control_vector_config_path} can not be found")

        if not no_register:
            self.init_heart_beat()

    async def get_context_len(self):
        if self.context_len is not None:
            return self.context_len

        # 优先从环境变量中获取 context_len
        context_len = os.getenv("MODEL_MAX_LEN")
        if context_len is None or len(context_len) <= 0:
            # 否则尝试从模型配置文件中获取 context_len
            model_config = await self.engine.get_model_config()
            context_len = model_config.max_model_len

        try:
            context_len = int(context_len)
        except (TypeError, ValueError) as ex:
            raise ValueError(f"context len value error, context_len: {context_len}", ex)
        assert(context_len > 0)

        self.context_len = context_len
        return self.context_len

    @generate_stream_exception_handler(logger)
    async def generate_stream(self, params):
        self.call_ct += 1
        start_time = time.time()

        context = params.pop("prompt", None)
        messages = params.get("messages", [None])
        system_ext = params.get("system_ext", None)
        max_new_tokens = params.get("max_new_tokens", 256)
        min_tokens = params.get("min_tokens", None)
        ignore_eos = params.get("ignore_eos", False) # V0 版本中 ignore_eos 参数没有必须为 bool 类型
        request_model_name = params.get("model", "").lower()
        # completions和chat/completions接口对于该字段含义不同，completions接口为int，chat/completions接口为bool
        logprobs = params.get("logprobs", None)
        num_top_logprobs = 0
        sampling_logprobs_num = None # 采样logprobs个数为None时不返回logprobs，否则会采样返回n+1个logprobs
        if logprobs is not None:
            if isinstance(logprobs, int):
                sampling_logprobs_num = logprobs
                num_top_logprobs = logprobs
            elif isinstance(logprobs, bool):
                if logprobs:
                    num_top_logprobs = params.get("top_logprobs", 0)
                    sampling_logprobs_num = num_top_logprobs
            else:
                raise ValueError(
                    f"Invalid logprobs value: {logprobs}")

        # If the engine is dead, raise the engine's DEAD_ERROR.
        # This is required for the streaming case, where we return a
        # success status before we actually start generating text :).
        if self.engine.errored:
            raise self.engine.dead_error

        tokenizer = await self.engine.get_tokenizer()
        model_max_len = await self.get_context_len()

        # 处理请求参数: 采样相关参数
        model_version = os.getenv("MODEL_ID", "unknown")
        request_id = params.pop("request_id")

        # TODO REFACTOR BEGIN: 重构采样参数处理逻辑
        # TODO 支持 random_seed 参数

        # 处理部分采样参数，参数来源可定位
        tracked_params = self.build_and_check_tracked_params(request_model_name, system_ext, params)

        chat_mode = None
        lang = None
        # 处理请求参数：从 system_ext 中获取 chat_mode 和 lang
        if isinstance(system_ext, dict):
            chat_mode = system_ext.get("chat_mode", None)
            lang = str(system_ext.get("language", None))

        stop_str = params.get("stop", None)
        stop_token_ids = params.get("stop_token_ids", None) or []
        if tokenizer.eos_token_id is not None:
            stop_token_ids.append(tokenizer.eos_token_id)
        echo = params.get("echo", True)
        best_of = params.get("best_of", None)
        adapter_name = params.get("adapter_name", None)

        # TODO 最小改动，当前zrole业务使用system_ext传递cv adapter，在worker中处理
        # 如果后续其他业务有其他传入方式，可以在api层统一处理到新的字段传入
        use_cv = system_ext.get("use_control_vector", False) if system_ext else False
        cv_adapter_name = None
        if self.enable_control_vector and use_cv:
            cv_adapter_name = system_ext["enhance_personality_type"]

        # Handle stop_str
        stop = set()
        if isinstance(stop_str, str) and stop_str != "":
            stop.add(stop_str)
        elif isinstance(stop_str, list) and stop_str != []:
            stop.update(stop_str)

        for tid in stop_token_ids:
            if tid is not None:
                stop.add(tokenizer.decode(tid))

        if request_model_name.startswith("zroleplay"): # tips: crushie使用INFER_STOP_STR
            env_stop_str = os.getenv("PROMPT_STOP_STR", "UNSET")
            if env_stop_str != "UNSET":
                env_stop_list = env_stop_str.split(",")
                stop.update(env_stop_list)

        env_stop_str = os.getenv("INFER_STOP_STR", None)
        if env_stop_str is not None:
            env_stop_list = env_stop_str.split(",")
            stop.update(env_stop_list)

        # TODO REFACTOR END: 重构采样参数处理逻辑


        # 请求参数处理： prompt 相关
        # TODO REFACTOR: use construct_prompt to replace the following code
        enable_thinking = params.get("enable_thinking", False)

        if self.tokenizer_enable_chat_template:
            # 使用 tokenizer 的 chat template 生成 prompt
            if (messages is None) or (len(messages) <= 0):
                raise ValueError("messages value can not be empty while load chat template from tokenizer is specified")

            # Validate messages type and content
            if not isinstance(messages, list):
                raise ValueError(f"messages must be a list, got {type(messages)}")

            if any(msg is None for msg in messages):
                raise ValueError("messages list cannot contain None values")

            try:
                context = tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=self.tokenizer_add_generation_prompt, enable_thinking=enable_thinking
                )
                logger.info(
                    f"tokenizer.apply_chat_template for messages, model_name: {request_model_name}, "
                    f"before: {messages}, after: {context}"
                )
            except Exception as e:
                err_msg = str(e).replace("\n", '\\n').replace("\t", '\\t')
                raise ValueError(f"tokenizer.apply_chat_template error, message: {err_msg}, messages: {messages}")
        elif request_model_name.startswith("crushie") and system_ext is None:
            logger.error("FIXME - should not hit here, deprecated code called")
            # FIXME 临时兼容crushie新老逻辑，认为tokenizer_enable_chat_template=True, add_generation_prompt=True，crushie版本更新后删除该部分
            # 使用 tokenizer 的 chat template 生成 prompt
            if (messages is None) or (len(messages) <= 0):
                raise ValueError("messages value can not be empty while load chat template from tokenizer is specified")

            # Validate messages type and content
            if not isinstance(messages, list):
                raise ValueError(f"messages must be a list, got {type(messages)}")

            if any(msg is None for msg in messages):
                raise ValueError("messages list cannot contain None values")

            try:
                context = tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=True, enable_thinking=False,
                )
                logger.info(
                    f"tokenizer.apply_chat_template for messages, model_name: {request_model_name}, "
                    f"before: {messages}, after: {context}"
                )
            except Exception as e:
                err_msg = str(e).replace("\n", '\\n').replace("\t", '\\t')
                raise ValueError(f"tokenizer.apply_chat_template error, message: {err_msg}, messages: {messages}")
        else:
            # 使用 prompt builder 生成 prompt: 仅支持 zroleplay/crushie 相关模型
            if (context is None or len(context) <= 0) and (
                request_model_name.startswith("zroleplay") or request_model_name.startswith("crushie") or request_model_name.startswith("pooca")
            ):
                assert isinstance(system_ext, dict)

                try:
                    context = self.get_prompt_from_prompt_builder(system_ext, max_new_tokens, request_model_name, model_max_len, tokenizer)
                    logger.info(
                        f"get_prompt_from_prompt_builder for messages, model_name: {request_model_name}, "
                        f"before: {system_ext}, after: {context}"
                    )
                except Exception as e:
                    err_msg = str(e).replace("\n", '\\n').replace("\t", '\\t')
                    raise ValueError(
                        f"get_prompt_from_prompt_builder error, message: {err_msg}, "
                        f"system_ext: {system_ext}, max_new_tokens: {max_new_tokens}, "
                        f"request_model_name: {request_model_name}, model_max_len: {model_max_len}"
                    )

        # prompt 参数校验: 值不能为空
        if context is None or len(context) <= 0:
            raise ValueError("Prompt is None or empty")

        # 处理thinking相关
        if enable_thinking and self.enable_reasoning and (not self.tokenizer_enable_chat_template or not self.tokenizer_add_generation_prompt):
            logging.warning(f"[THINKING WARN] model support reasoning mode and request want to think, but tokenizer's config \
                            may not support thinking, tokenizer_enable_chat_template: {self.tokenizer_enable_chat_template} \
                                tokenizer_add_generation_prompt: {self.tokenizer_add_generation_prompt}")
        parser_instance = None
        if enable_thinking and self.enable_reasoning and self.reasoning_parser_factory is not None:
            parser_instance = self.reasoning_parser_factory(tokenizer)

        # extra sampling params
        sampling_extra_params = {}
        if (guided_decoding_params := self.get_sampling_decoding_params()) is not None:
            sampling_extra_params['guided_decoding'] = guided_decoding_params


        # 打印请求参数
        logger.info(
            f"normalized request params - request_model_name: {request_model_name}, serve_model_name: {model_version}, "
            f"chat_mode: {chat_mode}, lang: {lang}, "
            f"tokenizer_chat_template: {self.tokenizer_enable_chat_template}, add_generation_prompt: {self.tokenizer_add_generation_prompt}, enable_thinking: {enable_thinking}, "
            f"tracked_params: [{tracked_params}], "
            f"context_len: {model_max_len}, stop: {stop}, echo: {echo}, best_of: {best_of}, adapter_name: {adapter_name}, cv_adapter_name: {cv_adapter_name}, ignore_eos: {ignore_eos}, logprobs: {logprobs}, "
            f"max_tokens: {max_new_tokens}, min_tokens: {min_tokens}, "
            f"thinking: {enable_thinking}, enable_reasoning: {self.enable_reasoning}, parser: {type(parser_instance).__name__ if parser_instance is not None else None}, "
            f"sampling_extra_params: {sampling_extra_params}, "
            f"x_request_id: {get_request_id()}, uber_trace_id: {get_uber_trace_id()}, "
            f"prompt: {context} "
        )

        # 采样参数
        sampling_params = SamplingParams(
            n=1,
            temperature=tracked_params.temperature,
            top_p=tracked_params.top_p,
            stop=list(stop),
            max_tokens=max_new_tokens,
            top_k=tracked_params.top_k,
            presence_penalty=tracked_params.presence_penalty,
            frequency_penalty=tracked_params.frequency_penalty,
            repetition_penalty=tracked_params.repetition_penalty,
            # best_of=best_of, # best_of is only supported by vllm v0, default is None
            ignore_eos=ignore_eos,
            logprobs=sampling_logprobs_num,
            # extra sampling params, dynamic params for sampling
            **sampling_extra_params
        )

        if min_tokens is not None:
            sampling_params.min_tokens = min_tokens

        adapter_name_real: str = None
        adapter_requests = {}
        if self.enable_control_vector and cv_adapter_name is not None and cv_adapter_name in self.adapters:
            adapter_name_real = cv_adapter_name
            adapter_requests["control_vector_request"] = ControlVectorRequest(
                cv_adapter_name,
                self.adapters[cv_adapter_name][0],
                self.adapters[cv_adapter_name][1],
            )
        elif self.enable_control_vector and cv_adapter_name is not None and cv_adapter_name not in self.adapters:
            x_request_id = get_request_id()
            valid_adapter_names = ",".join(self.adapters.keys())
            logger.warning(
                    f"Invalid cv adapter name: {cv_adapter_name}, valid adapters: {valid_adapter_names}, x_request_id: {x_request_id}, uber_trace_id: {get_uber_trace_id()}"
                )


        if (
            self.enable_lora
            and adapter_name is not None
            and adapter_name in self.adapters
        ):
            adapter_name_real = adapter_name
            adapter_requests["lora_request"] = LoRARequest(
                adapter_name,
                self.adapters[adapter_name][0],
                self.adapters[adapter_name][1],
            )
        else:
            if (
                self.enable_lora
                and adapter_name is not None
                and adapter_name not in self.adapters
            ):
                x_request_id = get_request_id()
                valid_adapter_names = ",".join(self.adapters.keys())
                logger.warning(
                    f"Invalid adapter name: {adapter_name}, valid adapters: {valid_adapter_names}, x_request_id: {x_request_id}, uber_trace_id: {get_uber_trace_id()}"
                )

        results_generator = self.engine.generate(
            context,
            sampling_params,
            request_id,
            **adapter_requests
        )

        is_first_token = True
        first_cost = 0
        total_cost = 0
        prompt_tokens = 0
        completion_tokens = 0
        completion_throughput = 0
        multi_token_steps = self.multi_token_steps
        cache_hit_ratio = 0.0
        previous_text_lens = [0] * params.get("n", 1)

        async for request_output in results_generator:
            total_cost = time.time() - start_time
            cache_hit_ratio = getattr(request_output.metrics, "cache_hit_ratio", 0.0)
            prompt = request_output.prompt
            text_outputs = [""] * len(request_output.outputs)
            reason_outputs = [""] * len(request_output.outputs)
            for idx, output in enumerate(request_output.outputs):
                if parser_instance is not None:
                    if use_custom_method(parser_instance):
                        reasoning_content, content = parser_instance.extract_reasoning_content_with_token_ids(output.text, output.token_ids, output.finish_reason)
                    else:
                        reasoning_content, content = parser_instance.extract_reasoning_content(output.text, None)
                    if echo:
                        text_outputs[idx] = prompt + content if content is not None else ""
                        reason_outputs[idx] = prompt + reasoning_content if reasoning_content is not None else ""
                    else:
                        text_outputs[idx] = content if content is not None else ""
                        reason_outputs[idx] = reasoning_content if reasoning_content is not None else ""
                else:
                    if echo:
                        text_outputs = [
                            prompt + output.text for output in request_output.outputs
                        ]
                    else:
                        text_outputs = [output.text for output in request_output.outputs]
                reason_outputs = " ".join(reason_outputs)
                text_outputs = " ".join(text_outputs)

            # Note: usage is not supported yet
            prompt_tokens = len(request_output.prompt_token_ids)
            completion_tokens = sum(
                len(output.token_ids) for output in request_output.outputs
            )
            content_completion_tokens = completion_tokens
            reasoning_completion_tokens = 0
            if parser_instance is not None:
                content_completion_tokens = sum(
                    len(parser_instance.extract_content_ids(output.token_ids)) for output in request_output.outputs
                )
                reasoning_completion_tokens = completion_tokens-content_completion_tokens

            completion_throughput = completion_tokens / total_cost

            if len(request_output.outputs) == 1:
                finish_reason = request_output.outputs[0].finish_reason
            else:
                finish_reason = [
                    output.finish_reason for output in request_output.outputs
                ]

            # skip to next token, except: first token, last token, every # token steps
            if (
                is_first_token
                or request_output.finished
                or completion_tokens % multi_token_steps == 0
            ):
                if is_first_token:
                    is_first_token = False
                    first_cost = total_cost

                # logprobs
                logprobs_info: Dict[str, List[Dict[str, any]]] = {}
                if logprobs is not None and isinstance(logprobs, bool):
                    # openai chat example
                    # "logprobs":{"content":[{"token":"?","logprob":-1.147242e-6,"bytes":[63],
                    # "top_logprobs":[{"token":"?","logprob":-1.147242e-6,"bytes":[63]},
                    # {"token":"?\n","logprob":-13.750001,"bytes":[63,10]}]}]
                    logprobs_content = []
                    try:
                        for output in request_output.outputs:
                            logprobs_content.extend(self._create_chat_logprobs(output.token_ids, output.logprobs, tokenizer, num_top_logprobs))
                        logprobs_info["content"] = logprobs_content
                    except Exception as exc:
                        logger.warning(f"internal error, {repr(exc)}, {str(exc)}, "
                                      f"trace: {traceback.format_exc()}")
                        logprobs_info.clear()
                elif logprobs is not None and isinstance(logprobs, int):
                    # openai completions example
                    # out_text_offset: list[int] = []
                    # out_token_logprobs: list[Optional[float]] = []
                    # out_tokens: list[str] = []
                    # out_top_logprobs: list[Optional[dict[str, float]]] = []
                    logprobs_info = self._create_completion_logprobs(
                            token_ids=output.token_ids,
                            top_logprobs=output.logprobs,
                            num_output_top_logprobs=num_top_logprobs,
                            tokenizer=tokenizer,
                            initial_text_offset=previous_text_lens[idx]
                        )
                    previous_text_lens[idx] = len(output.text)


                ret = {
                    "pod_name": pod_name,
                    "text": text_outputs,
                    "reasoning_text": reason_outputs,
                    "error_code": 0,
                    "model_version": model_version,
                    "usage": {
                        "first_cost": first_cost,
                        "cost": total_cost,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "content_completion_tokens": content_completion_tokens,
                        "reasoning_completion_tokens": reasoning_completion_tokens,
                        "total_tokens": prompt_tokens + completion_tokens,
                        "cache_hit_ratio": cache_hit_ratio,
                    },
                    "cumulative_logprob": [
                        output.cumulative_logprob for output in request_output.outputs
                    ],
                    "logprobs": logprobs_info if logprobs else None,
                    "finish_reason": None,  # only the last item set finish_reason value
                }

                if request_output.finished:
                    # FIXME send chunk message with finish_reason value and empty content
                    # final delta content must be "" for Poly:
                    # data: {"id":"chatcmpl-YrIsNwd","object":"chat.completion.chunk","created":1706600988,"model":"gpt-35-turbo-16k","choices":[{"index":0,"delta":{},"finish_reason":"length"}]}
                    yield json.dumps(ret) + "\n"

                ret["finish_reason"] = finish_reason
                yield json.dumps(ret) + "\n"

            else:
                continue
        stats = Stats(
            first_cost, total_cost, prompt_tokens, completion_tokens, cache_hit_ratio
        )
        self.metrics.log_prometheus(
            stats, {"model_name": served_model, "adapter_name": adapter_name_real, "is_stress": get_is_stress()}
        )
        logger.info(
            f"Request finished, request_id: {request_id}, first_cost: {first_cost:.4f}s, total_cost: {total_cost:.4f}s, completion_throughput: {completion_throughput:.2f}, prompt_tokens: {prompt_tokens}, completion_tokens: {completion_tokens}, result: {json.dumps(ret, ensure_ascii=False)}"
        )

    async def generate(self, params):
        async for x in self.generate_stream(params):
            pass
        return json.loads(x[:-1])

    async def embed(self, request_id: str, prompts: Union[List[str], str]) -> list:
        embeddings = []
        if isinstance(prompts, str):
            embeddings.append(await self._embed(request_id, prompts))
        elif isinstance(prompts, Iterable):
            semaphore = asyncio.Semaphore(10)
            tasks = [limit_concurrency(semaphore, self._embed, f"{request_id}_{idx}", prompt) for idx, prompt in enumerate(prompts)]
            embeddings = await asyncio.gather(*tasks, return_exceptions=True)
        else:
            raise ValueError(f"invalid prompts type: {type(prompts)}")
        for embedding in embeddings:
            if isinstance(embedding, Exception):
                logger.error(f"embedding error: {embedding}")
                raise embedding

        return np.vstack(embeddings)

    async def _embed(self, request_id: str, prompt: str):
        pooling_params = PoolingParams(task="embed")
        embed_generator = self.engine.encode(prompt, pooling_params, request_id=request_id)
        outputs = None
        async for x in embed_generator:
            outputs = x.outputs
        return outputs.data if outputs else None

    # reference vllm implementation
    def _create_chat_logprobs(
        self,
        token_ids,
        top_logprobs,
        tokenizer,
        num_output_top_logprobs: Optional[int] = None,
    ) -> list[dict[str, any]]:
        """Create OpenAI-style logprobs."""
        logprobs_content = []

        for i, token_id in enumerate(token_ids):
            step_top_logprobs = top_logprobs[i]
            if step_top_logprobs is None or step_top_logprobs.get(
                    token_id) is None:
                token = tokenizer.decode(token_id)

                logprobs_content.append({
                    "token": token,
                    "bytes": list(token.encode("utf-8", errors="replace")),
                })
            else:
                step_token = step_top_logprobs[token_id]
                step_decoded = step_token.decoded_token

                logprobs_content.append({
                    "token": self._get_decoded_token(step_token, token_id, tokenizer),
                    "logprob": max(step_token.logprob, -9999.0),
                    "bytes": None if step_decoded is None else list(
                            step_decoded.encode("utf-8", errors="replace")),
                    "top_logprobs": self._get_top_logprobs(
                        step_top_logprobs, num_output_top_logprobs,
                        tokenizer),
                })

        return logprobs_content

    def _create_completion_logprobs(
        self,
        token_ids,
        top_logprobs,
        num_output_top_logprobs,
        tokenizer,
        initial_text_offset: int = 0,
    ) -> Dict[str, Any]:
        """Create logprobs for OpenAI Completion API."""
        out_text_offset: list[int] = []
        out_token_logprobs: list[Optional[float]] = []
        out_tokens: list[str] = []
        out_top_logprobs: list[Optional[dict[str, float]]] = []

        last_token_len = 0

        for i, token_id in enumerate(token_ids):
            step_top_logprobs = top_logprobs[i]
            if step_top_logprobs is None:
                token = tokenizer.decode(token_id)

                out_tokens.append(token)
                out_token_logprobs.append(None)
                out_top_logprobs.append(None)
            else:
                step_token = step_top_logprobs[token_id]

                token = self._get_decoded_token(
                    step_token,
                    token_id,
                    tokenizer,
                )
                token_logprob = max(step_token.logprob, -9999.0)

                out_tokens.append(token)
                out_token_logprobs.append(token_logprob)

                # makes sure to add the top num_output_top_logprobs + 1
                # logprobs, as defined in the openai API
                # (cf. https://github.com/openai/openai-openapi/blob/
                # 893ba52242dbd5387a97b96444ee1c742cfce9bd/openapi.yaml#L7153)
                out_top_logprobs.append({
                    self._get_decoded_token(top_lp[1],
                                            top_lp[0],
                                            tokenizer):
                    max(top_lp[1].logprob, -9999.0)
                    for i, top_lp in enumerate(step_top_logprobs.items())
                    if num_output_top_logprobs >= i
                })

            if len(out_text_offset) == 0:
                out_text_offset.append(initial_text_offset)
            else:
                out_text_offset.append(out_text_offset[-1] + last_token_len)
            last_token_len = len(token)

        return {
            "text_offset": out_text_offset,
            "token_logprobs": out_token_logprobs,
            "tokens": out_tokens,
            "top_logprobs": out_top_logprobs,
        }

    def _get_top_logprobs(
            self,
            logprobs,
            top_logprobs,
            tokenizer
    ) -> list[dict[str, any]]:
        if top_logprobs is None:
            return None
        return [
            {
                "token": (token := self._get_decoded_token(p[1], p[0],tokenizer)),
                "logprob": max(p[1].logprob, -9999.0),
                "bytes": list(token.encode("utf-8", errors="replace")),
            }
            for i, p in enumerate(logprobs.items()) if top_logprobs and i < top_logprobs
        ]

    def _get_decoded_token(
            self,
            logprob,
            token_id,
            tokenizer) -> str:
        if logprob.decoded_token is not None:
            return logprob.decoded_token
        return tokenizer.decode(token_id)

    def build_and_check_tracked_params(
        self,
        request_model_name: str,
        system_ext: Optional[Dict],
        params: Dict[str, Any],
    ) -> TrackedSourceFields:
        # UPDATE PARAMS default -> request -> env -> infer_prams_file

        # default params
        # 采样相关参数默认值, 参考： https://docs.zuoyebang.cc/doc?fileId=1915304399382601730
        # sampling_default_val_top_k = -1
        # sampling_default_val_presence_penalty = 0.0
        # sampling_default_val_frequency_penalty = 0.0
        # sampling_default_val_repetition_penalty = 1.0
        # sampling_default_val_temperature = 1.0
        # sampling_default_val_top_p = 1.0
        tracked_params = TrackedSourceFields()
        # TODO 不同业务自行初始化值
        tracked_params.top_k = -1
        tracked_params.presence_penalty = 0.0
        tracked_params.frequency_penalty = 0.0
        tracked_params.repetition_penalty = 1.0
        tracked_params.temperature = 1.0
        tracked_params.top_p = 1.0

        # request params
        request_params = self._get_request_params(params)
        if request_params:
            tracked_params.update_with_source(request_params, FieldSource.REQUEST)

        # env params
        env_params = self._get_env_params(request_model_name)
        if env_params:
            tracked_params.update_with_source(env_params, FieldSource.ENVIRONMENT)

        # infer_params_file params
        if system_ext is not None:
            infer_file_params = self._get_infer_params(system_ext)
            if infer_file_params:
                tracked_params.update_with_source(infer_file_params, FieldSource.INFER_PARAMS_FILE)

        # CHECH PARAMS
        # check repetition_penalty 参数值范围检查
        if not 0.0 < tracked_params.repetition_penalty <= 2.0:
            raise ValueError(f"repetition_penalty must be in (0, 2], got {tracked_params.repetition_penalty}.")

        # TODO DEL 以下三行是老逻辑，使用warning代替
        # top_p = max(top_p, 1e-5)
        # if temperature <= 1e-5:
        #     top_p = 1.0
        if tracked_params.top_p < 1e-5:
            logger.warning(f"top_p value < 1e-5, got {tracked_params.top_p}.")
        if tracked_params.temperature < 1e-5:
            logger.warning(f"temperature value < 1e-5, got {tracked_params.temperature}.")

        return tracked_params

    def _get_request_params(self, params):
        request_params = {}
        if (top_k := params.get("top_k", None)) is not None:
            request_params["top_k"] = int(top_k)
        if (presence_penalty := params.get("presence_penalty", None)) is not None:
            request_params["presence_penalty"] = float(presence_penalty)
        if (frequency_penalty := params.get("frequency_penalty", None)) is not None:
            request_params["frequency_penalty"] = float(frequency_penalty)
        if (repetition_penalty := params.get("repetition_penalty", None)) is not None:
            request_params["repetition_penalty"] = float(repetition_penalty)
        if (temperature := params.get("temperature", None)) is not None:
            request_params["temperature"] = float(temperature)
        if (top_p := params.get("top_p", None)) is not None:
            request_params["top_p"] = float(top_p)
        return request_params

    def _get_env_params(self, request_model_name: str):
        env_params = {}
        # env 获得字符串可以直接判断是否是空字符或者None
        if presence_penalty := os.getenv("PRESENCE_PENALTY", None):
            env_params["presence_penalty"] = float(presence_penalty)
        if presence_penalty := os.getenv("INFER_PRESENCE_PENALTY", None):
            env_params["presence_penalty"] = float(presence_penalty)

        if frequency_penalty := os.getenv("FREQUENCY_PENALTY", None):
            env_params["frequency_penalty"] = float(frequency_penalty)
        if frequency_penalty := os.getenv("INFER_FREQUENCY_PENALTY", None):
            env_params["frequency_penalty"] = float(frequency_penalty)

        if repetition_penalty := os.getenv("REPETITION_PENALTY", None):
            env_params["repetition_penalty"] = float(repetition_penalty)
        if repetition_penalty := os.getenv("INFER_REPETITION_PENALTY", None):
            env_params["repetition_penalty"] = float(repetition_penalty)

        if temperature := os.getenv("INTER_TEMPERATURE", None):
            env_params["temperature"] = float(temperature)
        if temperature := os.getenv("INFER_TEMPERATURE", None):
            env_params["temperature"] = float(temperature)

        if top_p := os.getenv("INTER_TOP_P", None):
            env_params["top_p"] = float(top_p)
        if top_p := os.getenv("INFER_TOP_P", None):
            env_params["top_p"] = float(top_p)

        # TODO 待废弃代码逻辑，暂时保留
        if request_model_name.startswith("zroleplay") and not request_model_name.endswith("zroleplay-paralang"):
            env_params["presence_penalty"] = float(os.getenv("PRESENCE_PENALTY", "1.2"))
            env_params["frequency_penalty"] = float(os.getenv("FREQUENCY_PENALTY", "1.2"))

        return env_params

    def _get_infer_params(self, system_ext):
        assert isinstance(system_ext, dict) # system_ext 必须是dict

        infer_file_params = {}
        chat_mode = system_ext.get("chat_mode", None)
        lang = str(system_ext.get("language", None))
        if chat_mode is not None and self.infer_params is not None:
            if chat_mode not in self.infer_params: # chat_mode兜底使用default
                if "default" not in self.infer_params:
                    return infer_file_params
                chat_mode = "default"

            if lang not in self.infer_params[chat_mode]:
                if "OTHER" not in self.infer_params[chat_mode]:
                    # 强制无法推理，方便上线观察
                    raise ValueError(f"No infer_params found for chat_mode: {chat_mode}, lang: {lang}, self.infer_params: {self.infer_params}")
                lang = "OTHER"

            if (temperature := self.infer_params[chat_mode][lang].get("temperature", None)) is not None:
                infer_file_params["temperature"] = float(temperature)
            if (top_p := self.infer_params[chat_mode][lang].get("top_p", None)) is not None:
                infer_file_params["top_p"] = float(top_p)
            if (presence_penalty := self.infer_params[chat_mode][lang].get("presence_penalty", None)) is not None:
                infer_file_params["presence_penalty"] = float(presence_penalty)
            if (frequency_penalty := self.infer_params[chat_mode][lang].get("frequency_penalty", None)) is not None:
                infer_file_params["frequency_penalty"] = float(frequency_penalty)
            if (repetition_penalty := self.infer_params[chat_mode][lang].get("repetition_penalty", None)) is not None:
                infer_file_params["repetition_penalty"] = float(repetition_penalty)

        return infer_file_params


    async def truncate_prompt(self, prompt: str):
        max_model_length = await self.get_context_len()
        tokenizer = await self.engine.get_tokenizer()
        prompt_tokens = tokenizer.encode(prompt)
        if len(prompt_tokens) < max_model_length:
            return prompt
        truncated_prompt = tokenizer.decode(prompt_tokens[:max_model_length-1], skip_special_tokens=True)
        logger.warning(f"Truncating prompt, origin prompt: {prompt}, truncated prompt: {truncated_prompt}")
        return truncated_prompt

    def construct_chat_prompt(self, request_model_name: str, tokenizer, messages: List[Dict[str, Any]], **kwargs)->str:
        prompt = None

        if self.tokenizer_enable_chat_template:
            enable_thinking = kwargs.get("enable_thinking", False)

            # 使用 tokenizer 的 chat template 生成 prompt
            if (messages is None) or (len(messages) <= 0):
                raise ValueError("messages value can not be empty while load chat template from tokenizer is specified")

            # Validate messages type and content
            if not isinstance(messages, list):
                raise ValueError(f"messages must be a list, got {type(messages)}")

            if any(msg is None for msg in messages):
                raise ValueError("messages list cannot contain None values")

            try:
                prompt = tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=self.tokenizer_add_generation_prompt, enable_thinking=enable_thinking
                )
                logger.info(
                    f"tokenizer.apply_chat_template for messages, model_name: {request_model_name}, "
                    f"before: {messages}, after: {prompt}"
                )
            except Exception as e:
                err_msg = str(e).replace("\n", '\\n').replace("\t", '\\t')
                raise ValueError(f"tokenizer.apply_chat_template error, message: {err_msg}, messages: {messages}")

        else:
            # 使用 prompt builder 生成 prompt: 仅支持 zroleplay/crushie 相关模型
            system_ext = kwargs.get("system_ext", None)
            max_new_tokens = kwargs.get("max_new_tokens", 512)
            model_max_len = kwargs.get("model_max_len", 4096)
            if (prompt is None or len(prompt) <= 0) and (request_model_name.startswith("zroleplay") or request_model_name.startswith("crushie")):
                assert system_ext is not None

                try:
                    prompt = self.get_prompt_from_prompt_builder(system_ext, max_new_tokens, request_model_name, model_max_len, tokenizer)
                    logger.info(
                        f"get_prompt_from_prompt_builder for messages, model_name: {request_model_name}, "
                        f"before: {system_ext}, after: {prompt}"
                    )
                except Exception as e:
                    err_msg = str(e).replace("\n", '\\n').replace("\t", '\\t')
                    raise ValueError(
                        f"get_prompt_from_prompt_builder error, message: {err_msg}, "
                        f"system_ext: {system_ext}, max_new_tokens: {max_new_tokens}, "
                        f"request_model_name: {request_model_name}, model_max_len: {model_max_len}"
                    )
        return prompt

# def release_worker_semaphore():
#     worker.semaphore.release()


# def acquire_worker_semaphore():
#     if worker.semaphore is None:
#         worker.semaphore = asyncio.Semaphore(worker.limit_worker_concurrency)
#     return worker.semaphore.acquire()


def create_background_tasks(request_id, request_time, request: Request):
    async def abort_request() -> None:
        await engine_client(request).abort(request_id)
        logger.info(
            f"Abort request, infer_request_id: {request_id}, time_cost: {time.time() - request_time:.4f}s"
        )

    background_tasks = BackgroundTasks()
    # background_tasks.add_task(release_worker_semaphore)
    background_tasks.add_task(abort_request)
    return background_tasks


def base(request: Request) -> OpenAIServing:
    # Reuse the existing instance
    return tokenization(request)


def tokenization(request: Request) -> OpenAIServingTokenization:
    return request.app.state.openai_serving_tokenization


def engine_client(request: Request) -> EngineClient:
    return request.app.state.engine_client


def vllm_worker(request: Request) -> VLLMWorker:
    return request.app.state.worker


if enable_scoring_api:
    def score(request: Request) -> Optional[OpenAIServingScores]:
        return request.app.state.openai_serving_scores

if enable_classification:
    def classify(request: Request) -> Optional[OpenAiServingClassification]:
        return request.app.state.openai_serving_classification


if enable_chat_completion:
    def chat(request: Request) -> Optional[OpenAIServingChat]:
        return request.app.state.openai_serving_chat

if enable_completion:
    def completion(request: Request) -> Optional[OpenAIServingCompletion]:
        return request.app.state.openai_serving_completion

@router.post("/worker_generate_stream")
async def api_generate_stream(request: Request):
    params = await request.json()
    # await acquire_worker_semaphore()
    # TODO: get request id from api
    request_time = time.time()
    x_request_id = get_request_id()
    request_id = random_uuid()
    stress_flag = get_stress_flag()
    params["request_id"] = request_id
    logger.info(
        f"Received stream request, params: {params}, x_request_id: {x_request_id}, infer_request_id: {request_id}, uber_trace_id: {get_uber_trace_id()}"
    )
    generator = vllm_worker(request).generate_stream(params)
    background_tasks = create_background_tasks(request_id, request_time, request)
    return StreamingResponse(
        generator, media_type="application/x-ndjson", background=background_tasks
    )


@router.post("/worker_generate")
async def api_generate(request: Request):
    params = await request.json()
    # await acquire_worker_semaphore()
    request_time = time.time()
    x_request_id = get_request_id()
    stress_flag = get_stress_flag()
    request_id = random_uuid()
    params["request_id"] = request_id
    logger.info(
        f"Received request, params: {params}, x_request_id: {x_request_id}, infer_request_id: {request_id}, uber_trace_id: {get_uber_trace_id()}"
    )
    output = await vllm_worker(request).generate(params)
    # release_worker_semaphore()
    await engine_client(request).abort(request_id)
    logger.info(
        f"Abort request, infer_request_id: {request_id}, time_cost: {time.time() - request_time:.4f}s"
    )
    return JSONResponse(output)


@router.post("/worker_get_status")
async def api_get_status(request: Request):
    return vllm_worker(request).get_status()


@router.post("/count_token")
async def api_count_token(request: Request):
    params = await request.json()
    prompt = params["prompt"]
    tokenizer = await engine_client(request).get_tokenizer()

    input_ids = tokenizer(prompt).input_ids
    ret = {
        "count": len(input_ids),
        "error_code": 0,
    }
    return ret


@router.post("/worker_get_conv_template")
async def api_get_conv(request: Request):
    params = await request.json()
    return vllm_worker(request).get_conv_template(model_path=params["model"])


@router.post("/model_details")
async def api_model_details(request: Request):

    context_len = await vllm_worker(request).get_context_len()
    ret = {
        "context_length": context_len
    }
    return ret

# TODO request & response 
@router.post("/worker_get_embedding")
async def api_get_embedding(request: Request):
    params = await request.json()
    x_request_id = get_request_id()
    prompt = params.get("prompt", None)
    result = await vllm_worker(request)._embed(x_request_id, prompt)
    if result is None:
        return JSONResponse(content={"result": None}, status_code=500)
    return JSONResponse({"result": result.tolist()})


@router.post("/worker_get_prompt")
async def api_get_conv(request: Request):
    params = await request.json()
    messages = params.get("messages", None)
    model = params.get("model", None)
    tokenizer_enable_chat_template = bool(int(os.getenv("TOKENIZER_ENABLE_CHAT_TEMPLATE", 0)))
    tokenizer_add_generation_prompt = bool(int(os.getenv("TOKENIZER_ADD_GENERATION_PROMPT", 0)))
    prompt = ""
    if tokenizer_enable_chat_template:
        assert (messages is not None) and (len(messages) > 0)
        tokenizer = await engine_client(request).get_tokenizer()

        prompt = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=tokenizer_add_generation_prompt
        )
    else:
        conv = vllm_worker(request).get_conv_template(model_path=model)["conv"]
        conv.messages = list(conv.messages)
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
    return prompt


# @app.post("/get_prompt_from_prompt_builder")
# async def api_get_prompt(request: Request):
#     params = await request.json()
#     system_ext = params.get("system_ext", None)
#     messages = params.get("messages", None)
#     assert system_ext is not None and messages is not None
#     x_request_id = get_request_id()
#     system_ext['messages'] = messages
#     prompt_version = os.getenv('PROMPT_VERSION', 'spe_system-0327')
#     system_ext['system_version'] = prompt_version
#     logger.info(
#         f"Prompt builder received request, params: {params}, x_request_id: {x_request_id}, uber_trace_id: {get_uber_trace_id()}"
#     )
#     system_ext['tokenizer'] = worker.tokenizer
#     pb = None
#     prompt = None
#     try:
#         from zroleplay_prompt_build.zroleplay_prompt_build import PromptBuilder  # lazy load
#         pb = PromptBuilder()
#         prompt = pb.get_prompt(**system_ext)
#     except Exception as exc:
#         logger.error(f"internal error, {repr(exc)}, {str(exc)}, \
#                         trace: {traceback.format_exc()}, system_ext: {system_ext}")
#     finally:
#         pb = None
#     # system_ext.pop("tokenizer")
#     return {"prompt": prompt}


@router.get("/ready")
async def ready(raw_request: Request):
    request_time = time.time()
    x_request_id = get_request_id()
    params = {
        "model": served_model,
        "max_new_tokens": 1,
        "prompt": "1+1=2,1+2=",
        "messages": [{"role": "user", "content": "1+1=2,1+2="}], # 适配 tokenizer apply template
        "temperature": 0,
        "ignore_eos": False,
        "echo": True,
    }
    request_id = random_uuid()
    task = os.environ.get("INFER_VLLM_TASK", "auto")

    await engine_client(raw_request).check_health()

    prompt = "1+1=2,1+2="
    output = None
    output_type = None
    print_output = None
    if only_pooling_encode:
        pooling_params = PoolingParams(task="embed")
        generator = engine_client(raw_request).encode(prompt, pooling_params, request_id)
        async for request_output in generator:
            output = request_output
            if isinstance(request_output, PoolingRequestOutput):
                output = request_output.outputs
                output_type = PoolingOutput
            else:
                raise ValueError(f"Unknown output type: {type(request_output)}, request_output: {request_output}")
            break
        print_output = output.data[0]  # embed只输出第一个值减少日志
    elif task == "classify":
        # classify ready checker
        pooling_params = PoolingParams(task="classify")
        generator = engine_client(raw_request).encode(prompt, pooling_params, request_id)
        async for request_output in generator:
            output = request_output
            if isinstance(request_output, PoolingRequestOutput):
                output = request_output.outputs
                output_type = PoolingOutput
            else:
                raise ValueError(f"Unknown output type: {type(request_output)}, request_output: {request_output}")
            break
    else:
        sampling_params = SamplingParams(
            max_tokens=1,
            temperature=0,
        )
        generator = engine_client(raw_request).generate(prompt, sampling_params, request_id)
        output = None
        output_type = None
        async for request_output in generator:
            output = request_output
            if enable_scoring_api and isinstance(request_output, PoolingRequestOutput):
                output = request_output.outputs
                output_type = PoolingOutput
            elif isinstance(request_output, RequestOutput):
                output = request_output.outputs[0]
                output_type = CompletionOutput
            else:
                raise ValueError(f"Unknown output type: {type(request_output)}, request_output: {request_output}")
            break
        print_output = output

    # release_worker_semaphore()
    await engine_client(raw_request).abort(request_id)
    logger.info(
        f"Abort health check request, infer_request_id: {request_id}, time_cost: {time.time() - request_time:.4f}s, model: {served_model}, prompt: {prompt}, result: {print_output}"
    )
    assert isinstance(output, output_type)

    return "succ"

if enable_scoring_api:
    @router.post("/score")
    @with_cancellation
    async def create_score(request: ScoreRequest, raw_request: Request):
        logger.info(f"Score request: {request.model_dump_json()}")

        handler = score(raw_request)
        if handler is None:
            return base(raw_request).create_error_response(
                message="The model does not support Score API")

        # 覆盖模型名称, 不验证模型名
        request.model = served_model

        generator = await handler.create_score(request, raw_request)
        result = generator.model_dump()

        logger.info(f"Score result: {result}")

        if isinstance(generator, ErrorResponse):
            logger.error(f"Score request: {request.model_dump_json()}, error response: {json.dumps(result)}")
            return JSONResponse(content=result, status_code=generator.code)
        elif isinstance(generator, ScoreResponse):
            logger.info(f"Score request: {request.model_dump_json()}, success response: {json.dumps(result)}")
            return JSONResponse(content=result)

        assert_never(generator)


    @router.post("/v1/score")
    @with_cancellation
    async def create_score_v1(request: ScoreRequest, raw_request: Request):
        logger.warning(
            "To indicate that Score API is not part of standard OpenAI API, we "
            "have moved it to `/score`. Please update your client accordingly.")

        return await create_score(request, raw_request)

if enable_classification:
    @router.post("/classify", dependencies=[Depends(validate_json_request)])
    @with_cancellation
    # @load_aware_call
    async def create_classify(request: ClassificationRequest,
                            raw_request: Request):
        handler = classify(raw_request)
        if handler is None:
            return base(raw_request).create_error_response(
                message="The model does not support Classification API")

        # 覆盖模型名称, 不验证模型名
        request.model = served_model

        generator = await handler.create_classify(request, raw_request)
        if isinstance(generator, ErrorResponse):
            return JSONResponse(content=generator.model_dump(),
                                status_code=generator.code)

        elif isinstance(generator, ClassificationResponse):
            return JSONResponse(content=generator.model_dump())

        assert_never(generator)

    @router.post("/chat/classify", dependencies=[Depends(validate_json_request)])
    @with_cancellation
    async def create_chat_classify(request: ChatClassificationRequest,
                            raw_request: Request):
        logger.info(
            f"Received chat classify request, request: {request}, x_request_id: {get_request_id()}"
        )
        handler = classify(raw_request)
        if handler is None:
            return base(raw_request).create_error_response(
                message="The model does not support Classification API")

        # contruct prompt from chat_classification_request
        worker = vllm_worker(raw_request)
        tokenizer = await worker.engine.get_tokenizer()
        model_max_len = await worker.get_context_len()
        prompt = worker.construct_chat_prompt(request.model,
                                              tokenizer,
                                              request.messages,
                                              system_ext=request.system_ext,
                                              model_max_len=model_max_len,
                                              max_new_tokens=1) # classify task don't need to generate tokens

        engine_classification_request = ChatClassificationRequest.to_engine_classification_request(EngineType.VLLM, served_model, prompt, request)

        logger.info(f"After contructing prompt, classification request: {engine_classification_request}")

        response = await handler.create_classify(engine_classification_request, raw_request)

        if isinstance(response, ErrorResponse):
            logger.error(f"Chat classification error result: {response}, model_version: {os.getenv('MODEL_ID', 'unknown')}")
            return JSONResponse(content=response.model_dump(),
                                status_code=response.code)

        elif isinstance(response, ClassificationResponse):
            # convert classification response to chat classification response
            resp = ChatClassificationResponse.from_engine_classification_response(EngineType.VLLM, request.model, response)
            logger.info(f"Chat classification result: {resp}, model_version: {os.getenv('MODEL_ID', 'unknown')}")
            return JSONResponse(content=resp.model_dump())

        assert_never(response)

    @router.post("/v1/classify")
    @with_cancellation
    async def create_score_v1(request: ScoreRequest, raw_request: Request):
        logger.warning(
            "To indicate that Classify API is not part of standard OpenAI API, we "
            "have moved it to `/classify`. Please update your client accordingly.")

        return await create_classify(request, raw_request)


def get_image_field_truncated_request_json(
    request: ChatCompletionRequest,
) -> str:
    # 转成 dict
    request_dict = request.model_dump(mode='python', exclude_none=True)
    
    # 处理每个消息
    for msg in request_dict.get("messages", []):
        # 只处理 user 消息
        if msg.get("role", "") != "user":
            continue
        
        content = msg.get("content", None)
        if not isinstance(content, list):
            continue
        
        # 处理每个 content part
        if  not isinstance(content, list):
            continue

        for part in content:
            if not part.get("type", "") == "image_url":
                continue

            image_url_obj = part.get("image_url", {})
            url = image_url_obj.get("url", "")
            
            if isinstance(url, str) and url:
                image_url_obj["url"] = truncate_long_base64_url(url)
    # 序列化
    return json.dumps(request_dict, ensure_ascii=False)

if enable_chat_completion:
    @router.post("/v1/chat/completions",
                dependencies=[Depends(validate_json_request)],
                responses={
                    HTTPStatus.OK.value: {
                        "content": {
                            "text/event-stream": {}
                        }
                    },
                    HTTPStatus.BAD_REQUEST.value: {
                        "model": ErrorResponse
                    },
                    HTTPStatus.NOT_FOUND.value: {
                        "model": ErrorResponse
                    },
                    HTTPStatus.INTERNAL_SERVER_ERROR.value: {
                        "model": ErrorResponse
                    }
                })
    @with_cancellation
    # @load_aware_call
    async def create_chat_completion(request: ChatCompletionRequest,
                                    raw_request: Request):
        params = await raw_request.json()
        handler = chat(raw_request)
        if handler is None:
            return base(raw_request).create_error_response(
                message="The model does not support Chat Completions API")

        #处理lora
        adapter_name = params.get("adapter_name", None)
        enable_thinking = params.get("enable_thinking", False)        
        thinking_budget = params.get("thinking_budget", 0)
        if not enable_thinking:
            thinking_budget = 0

        if not request.chat_template_kwargs:
                request.chat_template_kwargs = {}

        #这里需要显式关闭或者开启thinking, 因为qwen3系列是默认开启thinking的
        request.chat_template_kwargs["enable_thinking"] = enable_thinking #qwen3 only
        request.chat_template_kwargs["thinking_budget"] = thinking_budget # seed_oss only

        # 覆盖模型名称, 不验证模型名
        request_model = request.model
        if adapter_name:#  改成请求 lora 模型
            request.model = adapter_name
        else:
            request.model = served_model
        
        logger.info(
            f"Received chat completion request "
            f"normalized request params: request_model: {request_model},"
            f"adapter_name: {adapter_name}, served_model: {request.model},"
            f"request: {get_image_field_truncated_request_json(request=request)}"
        )

        # 准备响应头，添加 served_model,  因为如果用 lora 的话, vllm api 返回的 model 就是 lora 的名字了, 不是 base model 的名字
        response_headers = {X_SERVED_MODEL_HEADER_NAME: served_model}

        try:
            generator = await handler.create_chat_completion(request, raw_request)
        except Exception as e:
            logger.exception(f"Exception in create_chat_completion: {e}")
            raise  # 直接重新抛出，让 FastAPI 处理

        if isinstance(generator, ErrorResponse):
            # return JSONResponse(content=generator.model_dump(),status_code=generator.code)
            return JSONResponse(content=generator.model_dump(), status_code=500, headers=response_headers)

        elif isinstance(generator, ChatCompletionResponse):
            return JSONResponse(content=generator.model_dump(), headers=response_headers)

        return StreamingResponse(content=generator, media_type="text/event-stream", headers=response_headers)

if enable_completion:
    @router.post("/v1/completions",
                dependencies=[Depends(validate_json_request)],
                responses={
                    HTTPStatus.OK.value: {
                        "content": {
                            "text/event-stream": {}
                        }
                    },
                    HTTPStatus.BAD_REQUEST.value: {
                        "model": ErrorResponse
                    },
                    HTTPStatus.NOT_FOUND.value: {
                        "model": ErrorResponse
                    },
                    HTTPStatus.INTERNAL_SERVER_ERROR.value: {
                        "model": ErrorResponse
                    },
                })
    @with_cancellation
    # @load_aware_call
    async def create_completion(request: CompletionRequest, raw_request: Request):
        params = await raw_request.json()
        handler = completion(raw_request)
        if handler is None:
            return base(raw_request).create_error_response(
                message="The model does not support Completions API")

        #处理lora
        adapter_name = params.get("adapter_name", None)

        # 覆盖模型名称, 不验证模型名
        request_model = request.model
        if adapter_name:#  改成请求 lora 模型
            request.model = adapter_name
        else:
            request.model = served_model
        
        logger.info(
            f"Received completion request "
            f"normalized request params: request_model: {request_model},"
            f"adapter_name: {adapter_name}, served_model: {request.model},"
            f"request: {request.model_dump_json()}"
        )

        # 准备响应头，添加 served_model,  因为如果用 lora 的话, vllm api 返回的 model 就是 lora 的名字了, 不是 base model 的名字
        response_headers = {X_SERVED_MODEL_HEADER_NAME: served_model}

        try:
            generator = await handler.create_completion(request, raw_request)
        except OverflowError as e:
            raise HTTPException(status_code=HTTPStatus.BAD_REQUEST.value,
                                detail=str(e)) from e
        except Exception as e:
            raise HTTPException(status_code=HTTPStatus.INTERNAL_SERVER_ERROR.value,
                                detail=str(e)) from e

        if isinstance(generator, ErrorResponse):
            return JSONResponse(content=generator.model_dump(), status_code=500, headers=response_headers)
            # return JSONResponse(content=generator.model_dump(), status_code=generator.code)
        elif isinstance(generator, CompletionResponse):
            return JSONResponse(content=generator.model_dump(), headers=response_headers)

        return StreamingResponse(content=generator, media_type="text/event-stream", headers=response_headers)


@router.post("/keywords", dependencies=[Depends(validate_json_request)])
@with_cancellation
async def extract_keywords(request: KeywordsRequest, raw_request: Request):
    x_request_id = get_request_id()
    request_id = random_uuid()
    logger.info(
        f"Received keywords request, request: {request}, x_request_id: {x_request_id}, infer_request_id: {request_id}, uber_trace_id: {get_uber_trace_id()}"
    )
    prompt = request.prompt
    diversity = float(os.environ.get("INFER_KEYBERT_DIVERSITY", 0.7))
    top_n = int(os.environ.get("INFER_KEYBERT_TOP_N", 5))
    stop_words = os.environ.get("INFER_KEYBERT_STOP_WORDS", "english")
    if prompt is None or not isinstance(prompt, str) or len(prompt.strip()) == 0:
        return KeywordsResponse()
    worker_model = vllm_worker(raw_request)
    prompt = await worker_model.truncate_prompt(prompt)
    kbert = KeyBERT(x_request_id, model=worker_model)
    try:
        all_keys = await kbert.extract_keywords(prompt, keyphrase_ngram_range=(1, 2), stop_words=stop_words, use_mmr=True, diversity=diversity, top_n=top_n)
    except Exception as e:
        logger.error(f"Error when extracting keywords: {e}")
        return KeywordsResponse()
    trim_keys = []
    for key_ins in all_keys:
        if isinstance(key_ins, tuple) or isinstance(key_ins, list):
            trim_keys.append(key_ins[0])
        elif isinstance(key_ins, str):
            trim_keys.append(key_ins)
        else:
            continue
    return KeywordsResponse(keywords=trim_keys, model=served_model)

async def init_app_state(
    engine_client: EngineClient,
    state: State,
    args: Namespace,
) -> None:
    if version.parse(VLLM_VERSION) >= version.parse("v0.14.0"):
        await vllm_init_app_state(engine_client, state, args) # vllm 0.14.0后config参数有engine_client内部传递
    elif version.parse(VLLM_VERSION) < version.parse("v0.7.0"):
        # vllm 0.7.0 版本前，init_app_state 是同步函数
        model_config = await engine_client.get_model_config()
        vllm_init_app_state(engine_client, model_config, state, args)
    else:
        # vllm 0.7.0 - 0.8.4，init_app_state 参数为 model_config
        if version.parse(VLLM_VERSION) < version.parse("v0.8.5"):
            model_config = await engine_client.get_model_config()
            await vllm_init_app_state(engine_client, model_config, state, args)
        else:
            # vllm 0.8.5 版本后，init_app_state 参数从 model_config 变更为 vllm_config
            vllm_config = await engine_client.get_vllm_config()
            await vllm_init_app_state(engine_client, vllm_config, state, args)

    infer_params = None
    if os.getenv("INFER_ENABLE_PARAMS_FILE", "0") == "1":
        try:
            with open("./infer_params.json", "r", encoding="utf-8") as f:
                infer_params = json.load(f)
                logger.info(f"Load infer_params.json success, config: {infer_params}")
        except FileNotFoundError:
            logger.warning("File infer_params.json not found!")
        except BaseException as e:
            logger.warning(f"File infer_params.json read error: {e}")

    metrics = Metrics(["model_name", "adapter_name", "is_stress"])
    reasoning_parser = args.reasoning_parser if hasattr(args, "reasoning_parser") else None
    if version.parse(VLLM_VERSION) >= version.parse("v0.10.0") and reasoning_parser:
        enable_reasoning = True
    else:
        enable_reasoning = args.enable_reasoning if hasattr(args, "enable_reasoning") else False
    worker = VLLMWorker(
        args.controller_address,
        args.worker_address,
        worker_id,
        args.model_path,
        args.model_names,
        args.limit_worker_concurrency,
        args.no_register,
        engine_client,
        args.conv_template,
        args.multi_token_steps,
        args.enable_lora,
        args.adapter_names,
        args.lora_paths,
        enable_reasoning,
        reasoning_parser,
        args.enable_control_vector if vllm_support_cv else False ,
        args.control_vector_config_path if vllm_support_cv else '',
        metrics,
        infer_params,
    )
    state.worker = worker


def mount_metrics(app: FastAPI):
    # Lazy import for prometheus multiprocessing.
    # We need to set PROMETHEUS_MULTIPROC_DIR environment variable
    # before prometheus_client is imported.
    # See https://prometheus.github.io/client_python/multiprocess/
    from prometheus_client import (CollectorRegistry, make_asgi_app,
                                   multiprocess)

    prometheus_multiproc_dir_path = os.getenv("PROMETHEUS_MULTIPROC_DIR", None)
    if prometheus_multiproc_dir_path is not None:
        logger.info("vLLM to use %s as PROMETHEUS_MULTIPROC_DIR",
                    prometheus_multiproc_dir_path)
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)

        # Add prometheus asgi middleware to route /metrics requests
        metrics_app = make_asgi_app(registry=registry)
    else:
        # Add prometheus asgi middleware to route /metrics requests
        metrics_app = make_asgi_app()

    metrics_route = Mount("/metrics", metrics_app)
    runtime_metrics_route = Mount("/runtime-metrics", metrics_app)

    # Workaround for 307 Redirect for /metrics
    metrics_route.path_regex = re.compile("^/metrics(?P<path>.*)$")
    runtime_metrics_route.path_regex = re.compile("^/runtime-metrics(?P<path>.*)$")
    app.routes.append(metrics_route)
    app.routes.append(runtime_metrics_route)


def build_app(args: Namespace) -> FastAPI:
    if args.disable_fastapi_docs:
        app = FastAPI(openapi_url=None,
                      docs_url=None,
                      redoc_url=None,
                      lifespan=lifespan)
    else:
        app = FastAPI(lifespan=lifespan)
    app.include_router(router)
    app.root_path = args.root_path

    mount_metrics(app)

    app.add_middleware(MetricsMiddleWare, model_name=served_model)
    # add request_context_log middleware
    app.add_middleware(RequestIdContextMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=args.allowed_origins,
        allow_credentials=args.allow_credentials,
        allow_methods=args.allowed_methods,
        allow_headers=args.allowed_headers,
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_, exc):
        if version.parse(VLLM_VERSION) >= version.parse("v0.11.0"):
            from vllm.entrypoints.openai.protocol import ErrorInfo
            error_info = ErrorInfo(
                message=str(exc),
                type="BadRequestError",
                code=HTTPStatus.BAD_REQUEST.value,
            )
            err = ErrorResponse(error=error_info)
        else:
            err = ErrorResponse(
                message=str(exc),
                type="BadRequestError",
                code=HTTPStatus.BAD_REQUEST.value,
            )
        return JSONResponse(err.model_dump(),
                            status_code=HTTPStatus.BAD_REQUEST)

    return app

async def serve_http(app: FastAPI, sock: Optional[socket.socket], args: Namespace, uvicorn_kwargs: Any):
    if version.parse(VLLM_VERSION) < version.parse("v0.7.1"):
        return await vllm_serve_http(
            app,
            host=args.host,
            port=args.port,
            log_level=args.uvicorn_log_level,
            timeout_keep_alive=TIMEOUT_KEEP_ALIVE,
            ssl_keyfile=args.ssl_keyfile,
            ssl_certfile=args.ssl_certfile,
            ssl_ca_certs=args.ssl_ca_certs,
            ssl_cert_reqs=args.ssl_cert_reqs,
            **uvicorn_kwargs,
        )
    elif version.parse(VLLM_VERSION) < version.parse("v0.8.0"):
        return await vllm_serve_http(
            app,
            sock=sock,
            host=args.host,
            port=args.port,
            log_level=args.uvicorn_log_level,
            timeout_keep_alive=TIMEOUT_KEEP_ALIVE,
            ssl_keyfile=args.ssl_keyfile,
            ssl_certfile=args.ssl_certfile,
            ssl_ca_certs=args.ssl_ca_certs,
            ssl_cert_reqs=args.ssl_cert_reqs,
            **uvicorn_kwargs,
        )
    else:
        return await vllm_serve_http(
            app,
            sock=sock,
            enable_ssl_refresh=args.enable_ssl_refresh,
            host=args.host,
            port=args.port,
            log_level=args.uvicorn_log_level,
            # NOTE: When the 'disable_uvicorn_access_log' value is True,
            # no access log will be output.
            access_log=not args.disable_uvicorn_access_log,
            timeout_keep_alive=TIMEOUT_KEEP_ALIVE,
            ssl_keyfile=args.ssl_keyfile,
            ssl_certfile=args.ssl_certfile,
            ssl_ca_certs=args.ssl_ca_certs,
            ssl_cert_reqs=args.ssl_cert_reqs,
            **uvicorn_kwargs,
        )


async def run_server(args, **uvicorn_kwargs) -> None:
    logger.info("vLLM API server version %s", VLLM_VERSION)
    logger.info("serve_args: %s", args)

    if args.tool_parser_plugin and len(args.tool_parser_plugin) > 3:
        ToolParserManager.import_tool_parser(args.tool_parser_plugin)

    valide_tool_parses = ToolParserManager.tool_parsers.keys()
    if args.enable_auto_tool_choice \
        and args.tool_call_parser not in valide_tool_parses:
        raise KeyError(f"invalid tool call parser: {args.tool_call_parser} "
                       f"(chose from {{ {','.join(valide_tool_parses)} }})")

    # workaround to make sure that we bind the port before the engine is set up.
    # This avoids race conditions with ray.
    # see https://github.com/vllm-project/vllm/issues/8204
    sock_addr = (args.host or "", args.port)
    sock = create_server_socket(sock_addr)

    def signal_handler(*_) -> None:
        # Interrupt server on sigterm while initializing
        raise KeyboardInterrupt("terminated")

    signal.signal(signal.SIGTERM, signal_handler)

    async with build_async_engine_client(args) as engine_client:
        app = build_app(args)

        await init_app_state(engine_client, app.state, args)

        shutdown_task = await serve_http(app, sock=sock, args=args, uvicorn_kwargs=uvicorn_kwargs)

    # NB: Await server shutdown only after the backend context is exited
    try:
        await shutdown_task
    finally:
        sock.close()

def make_arg_parser(parser: FlexibleArgumentParser) -> FlexibleArgumentParser:
    parser = vllm_make_arg_parser(parser)

    parser.add_argument(
        "--controller-address", type=str, default="http://localhost:21001"
    )
    parser.add_argument("--model-path", type=str, default="lmsys/vicuna-7b-v1.5")
    parser.add_argument("--limit-worker-concurrency", type=int, default=1024)
    parser.add_argument("--no-register", action="store_true")
    parser.add_argument("--num-gpus", type=int, default=1)
    parser.add_argument("--multi-token-steps", type=int, default=5)
    parser.add_argument("--conv-template", type=str, default=None, help="Conversation prompt template.")
    parser.add_argument("--adapter-names", type=str, default=None)
    parser.add_argument("--lora-paths", type=str, default=None)

    return parser

def validate_parsed_serve_args(args: argparse.Namespace):
    vllm_validate_parsed_serve_args(args)

if __name__ == "__main__":
    # NOTE(simon):
    # This section should be in sync with vllm/scripts.py for CLI entrypoints.
    parser = FlexibleArgumentParser(
        description="vLLM OpenAI-Compatible RESTful API server.")
    parser = make_arg_parser(parser)
    args = parser.parse_args()

    args.worker_address = f"http://{args.host}:{args.port}"
    if args.num_gpus > 1:
        args.tensor_parallel_size = args.num_gpus

    if args.model_path is None:
        raise ValueError("model_path cannot be empty")
    args.model = args.model_path  # for vllm: AsyncEngineArgs.model

    # initial model name
    model_version = os.getenv("MODEL_ID")
    if model_version is not None:
        served_model = model_version
    else:
        served_model = args.model_path
    args.model_names = [served_model]

    # 在这里设置 lora_modules
    if args.enable_lora and  not args.lora_modules:
        lora_config = validate_and_parse_lora_config(args.adapter_names, args.lora_paths, served_model)
        args.lora_modules = lora_config.lora_modules_for_vllm_serve


    vllm_validate_parsed_serve_args(args)

    uvloop.run(run_server(args))
