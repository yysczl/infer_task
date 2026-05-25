"""
A model worker that executes the model based on vLLM.

See documentations at docs/vllm_integration.md
"""
import yaml
import argparse
import asyncio
import copy
import functools
import json
import logging
import uuid
import queue
import time
import traceback
import threading
from functools import partial
import yaml
from typing import Iterable, List, Dict, Any

from fastapi import FastAPI, Request, BackgroundTasks
from fastapi.responses import StreamingResponse, JSONResponse
from fastchat.serve.model_worker import (
    BaseModelWorker,
    worker_id,
)
from fastchat.utils import get_context_length
from fastapi import FastAPI, BackgroundTasks, status, HTTPException
import uvicorn
import numpy as np
from transformers import LlamaTokenizer
import tritonclient.grpc as grpcclient
from tritonclient.utils import InferenceServerException, np_to_triton_dtype
from pylib.zlog.logger import build_logger, LOGGING_CONFIG
from pylib.fastapi import (
    RequestIdContextMiddleware,
    default_exception_handler,
    get_request_id,
)
from fastchat.serve.triton_worker_util import (
    LlamaTritonRequestBuilder,
    LlamaTritonRequest,
    LlamaTritonResponse,
    LlamaTritonInfer,
    LlamaTritonResponseHandler,
)
from fastchat.protocol.openai_api_protocal_extend import UsageInfoExtend


class UserData:
    def __init__(self):
        self._response_queue = queue.Queue()


def callback(user_data, result, error):
    # 结果输出
    if error:
        user_data._response_queue.put(error)
    else:
        user_data._response_queue.put(result)


def prepare_tensor(name, input):
    t = grpcclient.InferInput(name, input.shape, np_to_triton_dtype(input.dtype))
    t.set_data_from_numpy(input)
    return t


def partial_stop(output, stop_str):
    for i in range(0, min(len(output), len(stop_str))):
        if stop_str.startswith(output[-i:]):
            return True
    return False


MAX_CACHE_SIZE = 8  # 缓存的最大请求数
MAX_CACHE_INTERVAL = 2  # 转发间隔时间（秒）
TIMEOUT_THRESHOLD = 10  # 用户请求等待时长的阈值（秒）
REQUEST_TIMEOUT_SECONDS = 90  # 用户请求全局最大处理时长（秒）
INFER_RESULT_INTERVAL = 10  # 推理结果消息最大间隔（秒），超过 10 s 没有消息返回


class TritonResponseHandler(LlamaTritonResponseHandler):
    def __init__(self, result_queue: asyncio.Queue) -> None:
        self.result_queue = result_queue

    def __call__(
        self, response: LlamaTritonResponse, exception: Exception = None
    ) -> Any:
        logging.info(f"TritonResponseHandler: {response.usage_info}")
        infer_request_id = response.request_id
        assert infer_request_id != None and len(infer_request_id) > 0

        result_queue = self.result_queue
        if result_queue is None:
            logging.warning(f"request {infer_request_id} - result queue not found")
            return

        try:
            result = {
                "error_code": 0,
                "text": response.output_tokens,
                "stopped": response.stopped,
                "finish_reason": response.finish_reason,
                "usage": response.usage_info.dict(),
            }
            result_queue.put_nowait(result)
        except Exception as exc:
            logging.exception(f"request {infer_request_id} - failed put item, {exc}")


class TritonWorker(BaseModelWorker):
    def __init__(
        self,
        controller_addr: str,
        worker_addr: str,
        worker_id: str,
        model_path: str,
        model_names: List[str],
        limit_worker_concurrency: int,
        no_register: bool,
        triton_address: str,
        max_request_cache_size: int,
        max_request_cache_interval: float,
    ):
        if type(model_names) == str:
            model_names = [model_names]

        super().__init__(
            controller_addr,
            worker_addr,
            worker_id,
            model_path,
            model_names,
            limit_worker_concurrency,
        )
        self.triton_address = triton_address
        self.tokenizer = LlamaTokenizer.from_pretrained(config["model_path"])
        if self.tokenizer.pad_token == None:
            self.tokenizer.pad_token = self.tokenizer.eos_token

        # TODO read context_len from model config
        # self.context_len = get_context_length()
        self.context_len = 2048

        if not no_register:
            self.init_heart_beat()

        if max_request_cache_size is None:
            max_request_cache_size = MAX_CACHE_SIZE

        if max_request_cache_interval is None:
            max_request_cache_interval = MAX_CACHE_INTERVAL

        self.requests_cache = asyncio.queues.Queue(maxsize=MAX_CACHE_SIZE * 128)
        self.request_queue_lock = threading.Lock()
        self.request_results = {}
        self.max_request_cache_size = max_request_cache_size
        self.max_request_cache_interval = max_request_cache_interval

        logging.info(
            f"[Triton worker] Loading the models [{self.model_names}] on worker {worker_id}, upstream: {self.triton_address}, request cache size: {self.max_request_cache_size}, interval: {self.max_request_cache_interval}"
        )

    # async def generate_stream1(self, params):
    #     self.call_ct += 1

    #     # TODO support batch size

    #     model_name = params.get("model")
    #     prompt = params.pop("prompt")
    #     len_prompt = len(prompt)
    #     top_k = params.get("top_k", 0)
    #     top_p = float(params.get("top_p", 1.0))
    #     beam_search_diversity_rate = float(
    #         params.get("beam_search_diversity_rate", 0.0)
    #     )
    #     temperature = float(params.get("temperature", 0.7))
    #     len_penalty = float(params.get("len_penalty", 0.0))
    #     repetition_penalty = float(params.get("repetition_penalty", 1.0))
    #     random_seed = params.get("random_seed", 0)
    #     is_return_log_probs = params.get("is_return_log_probs", False)
    #     beam_width = params.get("beam_width", 1)
    #     max_new_tokens = params.get("max_new_tokens", 512)
    #     echo = params.get("echo", False)
    #     stop_token_ids = params.get("stop_token_ids", None) or []
    #     stop_token_ids.append(self.tokenizer.eos_token_id)
    #     stop_str = params.get("stop", None)
    #     top_p = max(top_p, 1e-5)
    #     if temperature <= 1e-5:
    #         top_p = 1.0
    #     batch_sequences = [prompt]

    #     # 生成一个随机的UUID
    #     random_uuid = uuid.uuid4()
    #     request_id = random_uuid.hex
    #     batch_tokens = self.tokenizer(batch_sequences)
    #     input_echo_len = len(batch_tokens["input_ids"][0])
    #     input_ids = np.array(batch_tokens["input_ids"], dtype=np.uint32)
    #     input_length = input_ids.shape[1]
    #     batch_size = len(batch_sequences)

    #     input_lengths = (input_length * np.ones([batch_size, 1])).astype(np.uint32)
    #     request_output_len = max_new_tokens * np.ones([input_ids.shape[0], 1]).astype(
    #         np.uint32
    #     )
    #     runtime_top_k = (top_k * np.ones([input_ids.shape[0], 1])).astype(np.uint32)
    #     runtime_top_p = top_p * np.ones([input_ids.shape[0], 1]).astype(np.float32)
    #     beam_search_diversity_rate = beam_search_diversity_rate * np.ones(
    #         [input_ids.shape[0], 1]
    #     ).astype(np.float32)
    #     temperature = temperature * np.ones([input_ids.shape[0], 1]).astype(np.float32)
    #     len_penalty = len_penalty * np.ones([input_ids.shape[0], 1]).astype(np.float32)
    #     repetition_penalty = repetition_penalty * np.ones(
    #         [input_ids.shape[0], 1]
    #     ).astype(np.float32)
    #     random_seed = random_seed * np.ones([input_ids.shape[0], 1]).astype(np.uint64)
    #     is_return_log_probs = is_return_log_probs * np.ones(
    #         [input_ids.shape[0], 1]
    #     ).astype(bool)
    #     beam_width = (beam_width * np.ones([input_ids.shape[0], 1])).astype(np.uint32)

    #     start_ids = 1 * np.ones([batch_size, 1]).astype(np.uint32)  # <s>
    #     end_ids = 2 * np.ones([batch_size, 1]).astype(np.uint32)  # </s>

    #     inputs_ = [
    #         prepare_tensor("input_ids", input_ids),
    #         prepare_tensor("input_lengths", input_lengths),
    #         prepare_tensor("request_output_len", request_output_len),
    #         prepare_tensor("runtime_top_k", runtime_top_k),
    #         prepare_tensor("runtime_top_p", runtime_top_p),
    #         prepare_tensor("beam_search_diversity_rate", beam_search_diversity_rate),
    #         prepare_tensor("temperature", temperature),
    #         prepare_tensor("len_penalty", len_penalty),
    #         prepare_tensor("repetition_penalty", repetition_penalty),
    #         prepare_tensor("random_seed", random_seed),
    #         prepare_tensor("is_return_log_probs", is_return_log_probs),
    #         prepare_tensor("beam_width", beam_width),
    #         prepare_tensor("start_id", start_ids),
    #         prepare_tensor("end_id", end_ids),
    #     ]
    #     user_data = UserData()

    #     # TODO update model name in triton worker config
    #     model_name = "fastertransformer"

    #     # 创建 Triton 客户端
    #     with grpcclient.InferenceServerClient(
    #         url=self.triton_address, verbose=False
    #     ) as triton_client:
    #         print(f"send request, {request_id}")
    #         # 发送流式推理请求
    #         triton_client.start_stream(callback=partial(callback, user_data))
    #         triton_client.async_stream_infer(
    #             model_name=model_name,
    #             inputs=inputs_,
    #             request_id=request_id,
    #             enable_empty_final_response=True,
    #         )

    #         # 通过max_new_tokens可以控制最多的token数
    #         import time

    #         first_cost = 0
    #         start_time = time.time()
    #         for i in range(max_new_tokens):
    #             data_item = user_data._response_queue.get()
    #             # print(f"hahahha,completed_requests:{request_id}, {data_item}")
    #             if first_cost == 0:
    #                 first_cost = time.time() - start_time

    #             if type(data_item) == InferenceServerException:
    #                 raise data_item
    #             else:
    #                 response = data_item.get_response()
    #                 if not response.id:
    #                     raise ValueError(
    #                         "No response id found. Was a request_id provided?"
    #                     )
    #                 assert response.id == request_id

    #             output_ids = data_item.as_numpy("output_ids")
    #             sequence = output_ids[0]
    #             total_tokens = 0
    #             stopped = False
    #             for token in sequence[0]:
    #                 if token in stop_token_ids and total_tokens > input_echo_len:
    #                     # print(f"token:{token}, stop_token_ids:{stop_token_ids}")
    #                     # stopped = True
    #                     break
    #                 total_tokens = total_tokens + 1
    #             # print(f"sequence:{sequence[0]}")
    #             if echo:
    #                 sequence_new = np.array([sequence[0][:total_tokens]])
    #                 rfind_start = len_prompt
    #             else:
    #                 sequence_new = np.array([sequence[0][input_echo_len:total_tokens]])
    #                 rfind_start = 0

    #             output_tokens = self.tokenizer.batch_decode(
    #                 sequence_new,
    #                 skip_special_tokens=True,
    #                 spaces_between_special_tokens=False,
    #             )
    #             output = output_tokens[0]
    #             # print(f"output:{output}")

    #             partially_stopped = False
    #             if stop_str:
    #                 if isinstance(stop_str, str):
    #                     pos = output.rfind(stop_str, rfind_start)
    #                     if pos != -1:
    #                         output = output[:pos]
    #                         stopped = True
    #                     else:
    #                         partially_stopped = partial_stop(output, stop_str)
    #                 elif isinstance(stop_str, Iterable):
    #                     for each_stop in stop_str:
    #                         pos = output.rfind(each_stop, rfind_start)
    #                         if pos != -1:
    #                             # print(f"each_stop:{json.dumps(each_stop)}, output:{output}")
    #                             output = output[:pos]
    #                             stopped = True
    #                             break
    #                         else:
    #                             partially_stopped = partial_stop(output, each_stop)
    #                             if partially_stopped:
    #                                 break
    #                 else:
    #                     raise ValueError("Invalid stop field type.")

    #             # print(f"output:{output}")
    #             if not partially_stopped:
    #                 output_batch_tokens = self.tokenizer.encode(output)
    #                 output_echo_len = len(output_batch_tokens) - 1
    #                 stop_time = time.time()
    #                 ret = {
    #                     "text": output,
    #                     "usage": {
    #                         # "prompt_tokens": input_echo_len,
    #                         # "completion_tokens": total_tokens - input_echo_len,
    #                         # "total_tokens": total_tokens,
    #                         "prompt_tokens": input_echo_len,
    #                         "completion_tokens": output_echo_len,
    #                         "total_tokens": output_echo_len + input_echo_len,
    #                         "first_cost": "%.6f" % (first_cost),
    #                         "cost": "%.6f" % (stop_time - start_time),
    #                     },
    #                     "error_code": 0,
    #                 }
    #                 yield json.dumps(ret).encode() + b"\0"

    #             # Detect final response. Parameters are oneof and we expect bool_param
    #             if (
    #                 response.parameters.get("triton_final_response") != None
    #                 and response.parameters.get("triton_final_response").bool_param
    #             ):
    #                 # print(f"triton_final_response:")
    #                 break

    #             if stopped:
    #                 # print(f"stopped:{stopped}")
    #                 break

    def count_token(self, params):
        prompt = params["prompt"]
        input_ids = self.tokenizer(prompt).input_ids
        input_echo_len = len(input_ids)

        ret = {
            "count": input_echo_len,
            "error_code": 0,
        }
        return ret

    def handle_triton_infer_exception(self, task: asyncio.Task):
        if task.exception():
            stack_str = traceback.format_exc()
            logging.error(
                f"[LlamaTritonInfer] unhandle exception: {str(task.exception())}, task: {task.get_name()}, stack: {stack_str}"
            )

        if task.done():
            logging.info(f"[LlamaTritonInfer] Done! task: {task.get_name()}")

    # deprecated
    # async def forward_request(self, requests):
    #     triton_address = self.triton_address
    #     triton_request_id = uuid.uuid4().hex
    #     # TODO initial triton_requests in requests_infer_loop
    #     triton_requests: List[LlamaTritonRequest] = []
    #     result_queues = {}

    #     # TODO add validation for request
    #     for request in requests:
    #         print(f"[forward_request]request data: {request}")
    #         infer_request_id = request.get("infer_request_id")
    #         params = request.get("params")
    #         result_queue = request.get("result_queue")
    #         assert infer_request_id != None and len(infer_request_id) > 0
    #         assert params != None
    #         assert result_queue != None and type(result_queue) == asyncio.Queue
    #         triton_request = LlamaTritonRequest(
    #             request_id=infer_request_id,
    #             model_name=params.get("model"),
    #             prompt=params.get("prompt"),
    #             top_k=params.get("top_k"),
    #             top_p=params.get("top_p"),
    #             beam_search_diversity_rate=params.get("beam_search_diversity_rate"),
    #             temperature=params.get("temperature"),
    #             len_penalty=params.get("len_penalty"),
    #             repetition_penalty=params.get("repetition_penalty"),
    #             random_seed=params.get("random_seed"),
    #             is_return_log_probs=params.get("is_return_log_probs"),
    #             request_output_len=params.get("max_new_tokens"),
    #             echo=params.get("echo"),
    #             stop_token_ids=params.get("stop_token_ids"),
    #             stop=params.get("stop"),
    #         )
    #         triton_requests.append(triton_request)
    #         result_queues[infer_request_id] = result_queue
    #     logging.info(
    #         f"forward requests: {len(requests)} requests, triton_request_id: {triton_request_id}, target: {triton_address}"
    #     )

    #     infer_task = asyncio.create_task(
    #         triton_infer.infer(
    #             triton_request_id=triton_request_id,
    #             requests=triton_requests,
    #             response_handler=TritonResponseHandler(result_queues),
    #         )
    #     )
    #     infer_task.set_name(f"triton_infer_{triton_request_id}")
    #     infer_task.add_done_callback(self.handle_triton_infer_exception)
        # await infer_task

    # deprecated
    # async def requests_infer_loop(self):
    #     first_request_ts = 0
    #     cache_interval = 0
    #     batch_requests = []

    #     requests_cache = self.requests_cache

    #     def handle_forward_request_exception(task: asyncio.Task):
    #         if task.exception():
    #             logging.error(f"[{task.get_name()}] exception: {task.exception()}")

    #         if task.done():
    #             logging.info(f"[{task.get_name()}] done!")

    #     log_time = 0
    #     max_cache_size = self.max_request_cache_size
    #     max_cache_interval = self.max_request_cache_interval

    #     while True:
    #         log_time += 1

    #         # 检查第一条请求接收到现在为止的时间间隔
    #         if len(batch_requests) >= 1:
    #             cache_interval = time.time() - first_request_ts

    #         if log_time % 50 == 0:
    #             logging.info(
    #                 f"[looping requests] cached: {len(batch_requests)}, pending: {requests_cache.qsize()}, max: {max_cache_size}, interval: {cache_interval}, interval max: {max_cache_interval}"
    #             )

    #         await asyncio.sleep(0.05)

    #         if len(batch_requests) >= max_cache_size or (
    #             len(batch_requests) > 0 and cache_interval >= max_cache_interval
    #         ):
    #             # TODO batch 发送请求
    #             logging.info(
    #                 f"[requests_infer_loop]forward_request_to_triton, count: {len(batch_requests)}, interval(s): {round(cache_interval, 4)}"
    #             )

    #             # await self.forward_request(batch_requests)
    #             forward_task = asyncio.create_task(self.forward_request(batch_requests))
    #             forward_task.set_name(f"forward_task:{log_time}")
    #             forward_task.add_done_callback(handle_forward_request_exception)

    #             first_request_ts = 0
    #             cache_interval = 0
    #             batch_requests = []

    #         # 如果满足条件，将缓存的用户请求全部转发给上游接口
    #         try:
    #             request_item = requests_cache.get_nowait()
    #             batch_requests.append(request_item)
    #             if len(batch_requests) == 1:
    #                 # 第一个请求
    #                 first_request_ts = time.time()

    #         except asyncio.QueueEmpty:
    #             # do nothing
    #             continue

    #         if len(batch_requests) <= 0:
    #             continue

    def normalize_genearte_params(self, params):
        model_name = params.get("model")
        prompt = params.pop("prompt")
        len_prompt = len(prompt)
        top_k = params.get("top_k", 0)
        top_p = float(params.get("top_p", 1.0))
        beam_search_diversity_rate = float(
            params.get("beam_search_diversity_rate", 0.0)
        )
        temperature = float(params.get("temperature", 0.7))
        len_penalty = float(params.get("len_penalty", 0.0))
        repetition_penalty = float(params.get("repetition_penalty", 1.0))
        random_seed = params.get("random_seed", 0)
        is_return_log_probs = params.get("is_return_log_probs", False)
        beam_width = params.get("beam_width", 1)
        max_new_tokens = params.get("max_new_tokens", 512)
        echo = params.get("echo", False)
        stop_token_ids = params.get("stop_token_ids", None) or []
        stop_token_ids.append(self.tokenizer.eos_token_id)
        stop_str = params.get("stop", None)
        top_p = max(top_p, 1e-5)
        if temperature <= 1e-5:
            top_p = 1.0

        normalized_params = {
            "model": model_name,
            "prompt": prompt,
            "top_k": top_k,
            "top_p": top_p,
            "beam_search_diversity_rate": beam_search_diversity_rate,
            "temperature": temperature,
            "len_penalty": len_penalty,
            "repetition_penalty": repetition_penalty,
            "random_seed": random_seed,
            "is_return_log_probs": is_return_log_probs,
            "beam_width": beam_width,
            "max_new_tokens": max_new_tokens,
            "echo": echo,
            "stop_token_ids": stop_token_ids,
            "stop": stop_str,
        }

        logging.info(
            f"[normalize_genearte_params] normalized: {normalized_params}, original: {params}"
        )

        return normalized_params

    def generate_stream(self, params):
        # todo request id support batch size
        tokenizer = self.tokenizer
        start_time = time.time()

        model_name = params.get("model")
        model_name = "fastertransformer"
        assert model_name is not None and len(model_name) > 0

        prompt = params.pop("prompt")
        top_k = params.get("top_k", 0)
        top_p = float(params.get("top_p", 0.7))
        beam_search_diversity_rate = float(params.get("beam_search_diversity_rate", 0.0))
        temperature = float(params.get("temperature", 0.7))
        len_penalty = float(params.get("len_penalty", 1.0))
        repetition_penalty = float(params.get("repetition_penalty", 1.2))
        random_seed = params.get("random_seed", 0)
        is_return_log_probs = params.get("is_return_log_probs", False)
        beam_width = params.get("beam_width", 1)
        max_new_tokens = params.get("max_new_tokens", 512)
        echo = params.get("echo", False)
        stop_token_ids = params.get("stop_token_ids", None) or []
        stop_token_ids.append(tokenizer.eos_token_id)
        top_p = max(top_p, 1e-5)
        if temperature <= 1e-5:
            top_p = 1.0
        batch_sequences = [prompt]

        # 生成一个随机的UUID
        random_uuid = uuid.uuid4()
        request_id = random_uuid.hex
        batch_tokens = tokenizer(batch_sequences)
        input_echo_len = len(batch_tokens["input_ids"][0])
        input_ids = np.array(batch_tokens["input_ids"], dtype=np.uint32)
        input_length = input_ids.shape[1]
        batch_size = len(batch_sequences)

        input_lengths = (input_length * np.ones([batch_size, 1])).astype(np.uint32)
        request_output_len = (max_new_tokens * np.ones([input_ids.shape[0], 1]).astype(np.uint32))
        runtime_top_k = (top_k * np.ones([input_ids.shape[0], 1])).astype(np.uint32)
        runtime_top_p = top_p * np.ones([input_ids.shape[0], 1]).astype(np.float32)
        beam_search_diversity_rate = beam_search_diversity_rate * np.ones([input_ids.shape[0], 1]).astype(np.float32)
        temperature = temperature * np.ones([input_ids.shape[0], 1]).astype(np.float32)
        len_penalty = len_penalty * np.ones([input_ids.shape[0], 1]).astype(np.float32)
        repetition_penalty = repetition_penalty * np.ones([input_ids.shape[0], 1]).astype(np.float32)
        random_seed = random_seed * np.ones([input_ids.shape[0], 1]).astype(np.uint64)
        is_return_log_probs = is_return_log_probs * np.ones([input_ids.shape[0], 1]).astype(bool)
        beam_width = (beam_width * np.ones([input_ids.shape[0], 1])).astype(np.uint32)

        start_ids = 1 * np.ones([batch_size, 1]).astype(np.uint32) # <s>
        end_ids = 2 * np.ones([batch_size, 1]).astype(np.uint32) # </s>

        inputs_ = [
            prepare_tensor("input_ids", input_ids),
            prepare_tensor("input_lengths", input_lengths),
            prepare_tensor("request_output_len", request_output_len),
            prepare_tensor("runtime_top_k", runtime_top_k),
            prepare_tensor("runtime_top_p", runtime_top_p),
            prepare_tensor("beam_search_diversity_rate", beam_search_diversity_rate),
            prepare_tensor("temperature", temperature),
            prepare_tensor("len_penalty", len_penalty),
            prepare_tensor("repetition_penalty", repetition_penalty),
            prepare_tensor("random_seed", random_seed),
            prepare_tensor("is_return_log_probs", is_return_log_probs),
            prepare_tensor("beam_width", beam_width),
            prepare_tensor("start_id", start_ids),
            prepare_tensor("end_id", end_ids)
        ]
        user_data = UserData()
        usage_info = UsageInfoExtend()

        first_cost = 0
        total_cost = 0

        # 创建 Triton 客户端
        with grpcclient.InferenceServerClient(url=self.triton_address, verbose=False) as triton_client:
            # 发送流式推理请求
            triton_client.start_stream(callback=partial(callback, user_data))
            triton_client.async_stream_infer(
                    model_name=model_name,
                    inputs=inputs_,
                    request_id=request_id,
                    enable_empty_final_response=True
                )

            # 通过max_new_tokens可以控制最多的token数
            for i in range(max_new_tokens):
                # print(f"hahahha,completed_requests:{completed_requests}")
                data_item = user_data._response_queue.get()
                if type(data_item) == InferenceServerException:
                    raise data_item
                else:
                    response = data_item.get_response()
                    if not response.id:
                        raise ValueError("No response id found. Was a request_id provided?")
                output_ids = data_item.as_numpy("output_ids")
                sequence = output_ids[0]
                total_tokens = input_echo_len
                for token in sequence[0][input_echo_len:]:
                    if token in stop_token_ids:
                        break
                    total_tokens = total_tokens + 1
                # print(f"sequence:{sequence[0]}")
                if echo:
                    sequence_new = np.array([sequence[0]])
                else:
                    sequence_new = np.array([sequence[0][input_echo_len:]])
                output_tokens = tokenizer.batch_decode(sequence_new, skip_special_tokens=True,spaces_between_special_tokens=False,)
                output = output_tokens[0]

                completion_tookens = total_tokens - input_echo_len
                prompt_tokens = input_echo_len
                total_cost = time.time() - start_time
                if i == 0:
                    first_cost = time.time() - start_time

                usage_info.total_tokens = total_tokens
                ret = {
                        "text": output,
                        "usage": {
                            "cost":total_cost,
                            "first_cost":first_cost,
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": total_tokens - input_echo_len,
                            "total_tokens": total_tokens,
                        },
                        "error_code": 0,
                    }
                yield json.dumps(ret).encode() + b"\0"
                # Detect final response. Parameters are oneof and we expect bool_param
                if response.parameters.get("triton_final_response") != None and response.parameters.get("triton_final_response").bool_param:
                    break

        #####################
        # deprecated
        #####################
        # result_queue = asyncio.Queue()
        # requests_cache = self.requests_cache
        # origin_request_id = get_request_id()
        # infer_request_id = uuid.uuid4().hex

        # with self.request_queue_lock:
        #     self.call_ct += 1
        #     self.request_results[infer_request_id] = result_queue

        # try:
        #     # 缓存用户请求数据
        #     requests_cache.put_nowait(
        #         {
        #             "origin_request_id": origin_request_id,
        #             "infer_request_id": infer_request_id,
        #             "params": params,
        #             "result_queue": result_queue,
        #         }
        #     )
        #     # 测试 QueueFull Exception
        #     # raise asyncio.QueueFull

        #     start_time = time.time()
        #     last_message_receive_ts = time.time()
        #     log_times = 0
        #     while True:
        #         time_cost = time.time() - start_time
        #         if log_times % 50 == 0:
        #             logging.info(
        #                 f"request wait for response, id: {infer_request_id}, time_cost: {time_cost}"
        #             )

        #         if time_cost > REQUEST_TIMEOUT_SECONDS:
        #             logging.warning(
        #                 f"timeout for response, id: {infer_request_id}, time_cost: {time_cost}"
        #             )
        #             # raise TimeoutError()
        #             break

        #         message_interval = time.time() - last_message_receive_ts
        #         if message_interval > INFER_RESULT_INTERVAL:
        #             logging.warning(
        #                 f"hit threshold for message interval, id: {infer_request_id}, interval: {message_interval}"
        #             )
        #             # raise TimeoutError()
        #             break

        #         # retrieve infer result from queue
        #         try:
        #             infer_result = result_queue.get_nowait()

        #             # infer result retrieved
        #             last_message_receive_ts = time.time()
        #             logging.info(
        #                 f"[worker:generate_stream] yield result,  infer_request_id: {infer_request_id}, result: {infer_result}, tried times: {log_times}"
        #             )

        #             yield json.dumps(infer_result).encode() + b"\0"

        #             if infer_result is not None and infer_result.get("stopped"):
        #                 break
        #         except asyncio.QueueEmpty:
        #             # no infer result retrieved
        #             pass

        #         await asyncio.sleep(0.1)
        #         log_times += 1
        #         # return {}
        # except asyncio.QueueFull as e:
        #     raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS)


app = FastAPI(title="triton_worker")

default_exception_handler(app)

# add request_context_log middleware
app.add_middleware(RequestIdContextMiddleware)


@app.on_event("startup")
async def startup():
    print("revieve startup event")
    # logging.info(f"Perform triton_worker.requests_infer_loop()")
    # asyncio.create_task(worker.requests_infer_loop())


@app.on_event("shutdown")
def shutdown_event():
    print("revieve shutdown event")


def release_worker_semaphore():
    worker.semaphore.release()


def acquire_worker_semaphore():
    if worker.semaphore is None:
        worker.semaphore = asyncio.Semaphore(worker.limit_worker_concurrency)
    return worker.semaphore.acquire()


def create_background_tasks():
    background_tasks = BackgroundTasks()
    background_tasks.add_task(release_worker_semaphore)
    return background_tasks


async def empty_generator():
    yield b""


@app.post("/worker_generate_stream")
async def api_generate_stream(request: Request):
    params = await request.json()
    # await acquire_worker_semaphore()
    generator = worker.generate_stream(params)
    # background_tasks = create_background_tasks()
    # return StreamingResponse(generator, background=background_tasks)
    return StreamingResponse(generator)


# @app.post("/worker_generate")
# async def api_generate(request: Request):
#     params = await request.json()
#     # TODO try & catch
#     logging.info(
#         f"worker_generate lock: {worker.call_ct}/{worker.limit_worker_concurrency}"
#     )
#     await acquire_worker_semaphore()
#     logging.info(f"worker_generate start: {request.headers}")
#     output = await worker.generate(params)
#     logging.info(f"worker_generate end: {request.headers}")
#     release_worker_semaphore()
#     return JSONResponse(output)


@app.post("/worker_get_embeddings")
async def api_get_embeddings(request: Request):
    params = await request.json()
    # await acquire_worker_semaphore()
    embedding = worker.get_embeddings(params)
    # release_worker_semaphore()
    return JSONResponse(content=embedding)


@app.post("/worker_get_status")
async def api_get_status(request: Request):
    return worker.get_status()


@app.post("/count_token")
async def api_count_token(request: Request):
    params = await request.json()
    return worker.count_token(params)


@app.post("/worker_get_conv_template")
async def api_get_conv(request: Request):
    request_js = await request.json()
    model_path = request_js["model"]
    return worker.get_conv_template(model_path)


@app.post("/model_details")
async def api_model_details(request: Request):
    return {"context_length": worker.context_len}


@app.get("/ready")
def ready():
    return "succ"
    # # 创建 Triton 客户端
    # with grpcclient.InferenceServerClient(url=worker.triton_address, verbose=True) as triton_client:
    #     if triton_client.is_server_ready() and triton_client.is_model_ready(worker.model_name):
    #         return "succ"
    # return "fail"


with open("conf/triton_worker.yaml", "r") as file:
    config = yaml.safe_load(file)

worker_id = str(uuid.uuid4())[:6]
build_logger("infer_worker", "infer_worker_triton")

logging.info(f"config: {config}")

worker_address = f"http://{config['host']}:{config['port']}"
worker = TritonWorker(
    controller_addr=None,
    worker_addr=worker_address,
    worker_id=worker_id,
    no_register=True,
    model_path=config["model_path"],
    model_names=config["model_name"],
    limit_worker_concurrency=config[
        "limit_model_concurrency"
    ],  # TODO update the config name
    triton_address=config["triton_address"],
    max_request_cache_size=config.get("max_request_cache_size"),
    max_request_cache_interval=config.get("max_request_cache_interval"),
)

if __name__ == "__main__":
    # parser = argparse.ArgumentParser()
    # parser.add_argument("--host", type=str, default="localhost")
    # parser.add_argument("--port", type=int, default=21002)
    # parser.add_argument("--triton-address", type=str, default="0.0.0.0:8703")
    # parser.add_argument("--limit-model-concurrency", type=int, default=5)
    # parser.add_argument("--model-path", type=str, default="/home/homework/models/zlm-v0.2/zlm-v0.2-run-30b-2023-05-29/checkpoint-22016")
    # parser.add_argument("--model-name", type=str, default="fastertransformer")

    # args = parser.parse_args()

    uvicorn.run(
        "triton_worker:app",
        host=config["host"],
        port=config["port"],
        log_level="info",
        log_config=LOGGING_CONFIG,
        workers=config.get("workers", 1),
    )
