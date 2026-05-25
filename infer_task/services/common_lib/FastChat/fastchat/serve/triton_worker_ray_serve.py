import asyncio
import concurrent.futures
import copy
import json
import logging
import threading
import time
import traceback
import uuid
from abc import ABC, abstractmethod
from functools import partial
from queue import Empty, Queue
from typing import Any, AsyncGenerator, Dict, Iterable, List, Union

import numpy as np
import ray
import redis.asyncio as redis
import yaml
from faker import Faker
from fastapi import BackgroundTasks, FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from fastchat.constants import (
    WORKER_API_EMBEDDING_BATCH_SIZE,
    WORKER_API_TIMEOUT,
    ErrorCode,
)
from fastchat.protocol.openai_api_protocal_extend import UsageInfoExtend
from fastchat.protocol.openai_api_protocol import ErrorResponse
from fastchat.serve.batching import (
    _BatchQueue2,
    _GeneratorResult,
    _LazyBatchQueueWrapper,
    _SingleRequest,
)
from fastchat.serve.model_worker import BaseModelWorker, worker_id
from fastchat.serve.triton_worker_util import (  # LlamaTritonInfer,; LlamaTritonResponseHandler,
    LlamaTritonRequest,
    LlamaTritonRequestBuilder,
    LlamaTritonResponse,
    RequestData,
    TritonModelWorker,
    partial_stop,
    prepare_tensor,
)
from fastchat.utils import get_context_length
from ray import serve
from ray.serve.handle import DeploymentHandle, DeploymentResponseGenerator
from ray.util.actor_pool import ActorPool
from ray.util.metrics import Counter, Gauge, Histogram
from redis.commands.search.query import NumericFilter
from starlette.requests import Request
from transformers import AutoConfig, AutoTokenizer
from tritonclient.grpc import InferenceServerClient, InferInput, InferResult
from tritonclient.utils import InferenceServerException, np_to_triton_dtype

from pylib.fastapi import (
    RequestIdContextMiddleware,
    SystemOverloadException,
    default_exception_handler,
    get_request_id,
    get_uber_trace_id,
)

# logger = logging.getLogger("ray.serve")


# import ray.util.queue
class UserData:
    def __init__(self):
        self._response_queue: Queue = Queue()


def triton_stream_infer_callback(
    user_data: UserData,
    result: InferResult,
    error: InferenceServerException,
):
    # error_message = None
    # debug_details = None
    # output_ids = None
    # stopped = False
    # if error:
    #     print(f"Error in triton_stream_infer_callback, {error}")
    #     stopped = True
    #     error_message = str(error)
    #     debug_details = str(error.debug_details)
    # else:
    #     response = result.get_response()
    #     if not response.id:
    #         error_message = "No response id found. Was a request_id provided?"
    #         stopped = True
    #     else:
    #         if (
    #             response.parameters.get("triton_final_response") != None
    #             and response.parameters.get("triton_final_response").bool_param
    #         ):
    #             print(f"result: {response.parameters}")
    #             stopped = True

    #         # sample 'output_ids': [[[1, 29871, 2345]], [[1, 23553, 4434, 42]]]
    #         output_ids = result.as_numpy("output_ids")
    #         if output_ids is None:
    #             error_message = "No output ids found.?"
    #             stopped = True

    # data_item = {
    #     "error_message": error_message,
    #     "debug_details": debug_details,
    #     "output_ids": output_ids,
    #     "stopped": stopped,
    # }
    # print(f"data_item.get('stopped'): {data_item.get('stopped')}, error_message: {error_message}, output_ids: {output_ids.shape}")
    # user_data._response_queue.put(data_item)

    if error:
        user_data._response_queue.put(error)
        logging.error(f"Triton infer result error: {error}")
        # raise (error)
    else:
        user_data._response_queue.put(result)
    # print(
    #     f"[infer:callback] id: {user_data.request_id} interval: {round(time_cost, 4)}"
    # )
    # logging.info(f"result: {result}")
    # infer_results_handler(error, result)


# def infer_real(requests: List[RequestData], max_tokens_num):
#     start_time = time.time()
#     batch_size = len(requests)
#     for i, request in enumerate(requests):
#         requests[i].queue_cost = round(time.time() - request.request_time, 4)

#     import numpy as np

#     for iter_idx in range(max_tokens_num):
#         # fake result data
#         batched_results = (iter_idx * np.ones([batch_size, max_tokens_num])).tolist()

#         # await asyncio.sleep(1)
#         time.sleep(1)
#         time_cost = time.time() - start_time
#         print(
#             f"[infer_real:begin] {iter_idx +1}/{max_tokens_num} - interval: {round(time_cost, 4)}"
#         )

#         results = []
#         stopped = False
#         for batch_idx, result in enumerate(batched_results):
#             request = requests[batch_idx]

#             request_cost = time.time() - request.request_time
#             if iter_idx == 0:
#                 request.initial_cost = round(request_cost, 4)

#             if iter_idx + 1 >= max_tokens_num:
#                 stopped = True

#             if stopped:
#                 request.full_cost = round(request_cost, 4)
#             request.infer_cost = round(request_cost, 4)
#             result = {
#                 "iter_idx": iter_idx,
#                 "prompt": request.params.get("prompt", ""),
#                 "enqueue_cost": request.enqueue_cost,
#                 "queue_cost": request.queue_cost,
#                 "infer_cost": request.infer_cost,
#                 "full_cost": request.full_cost,
#                 "data": result,
#             }
#             result_str = json.dumps(result) + "\n"
#             results.append(result_str)

#             requests[batch_idx] = request

#         time_cost = time.time() - start_time
#         print(
#             f"[infer_real:end] {iter_idx+1}/{max_tokens_num} - interval: {round(time_cost, 4)} data: {results}"
#         )

#         yield results


# @ray.remote(num_returns="dynamic")
# def infer(requests: List[RequestData], max_tokens_num):
#     return infer_real(requests, max_tokens_num)


# @ray.remote
# class TritonInferWorker:
#     def __init__(self) -> None:
#         self.call_cnt = 0

#     @ray.method(num_returns="dynamic")
#     def infer(self, requests: List[RequestData], max_tokens_num):
#         return infer_real(requests, max_tokens_num)

import ray.util.queue


class RawStreamer:
    def __init__(self, timeout: float = None):
        # self.q = ray.util.queue.Queue()
        self.q = Queue()
        self.stop_signal = None
        self.timeout = timeout
        # self.lock = threading.Lock()

    def put(self, values):
        # with self.lock:
        self.q.put(values)

    def end(self):
        # with self.lock:
        self.q.put(self.stop_signal)

    def __iter__(self):
        return self

    def __next__(self):
        result = self.q.get(timeout=self.timeout)
        if result == self.stop_signal:
            raise StopIteration()
        else:
            return result


# def generate_stream_batch_gate(
#     model_name,
#     triton_address,
#     tokenizer: AutoTokenizer,
#     triton_request_id: str,
#     requests: List[RequestData],
#     streamer: RawStreamer,
#     start_stream_timeout=None,
#     stream_infer_timeout=None,
# ):
#     infer_actor = TritonInferActor.remote(
#         model_name,
#         triton_address,
#         tokenizer,
#     )
#     result = infer_actor.generate_stream_batch.remote(
#         triton_request_id,
#         requests,
#         streamer,
#         start_stream_timeout,
#         stream_infer_timeout,
#     )
#     # result = generate_stream_batch.remote(
#     #     model_name,
#     #     triton_address,
#     #     tokenizer,
#     #     triton_request_id,
#     #     requests,
#     #     streamer,
#     #     start_stream_timeout,
#     #     stream_infer_timeout,
#     # )
#     print("custom thread pool - generate_stream_batch", result)
#     return ray.get(result)


def generate_stream_batch(
    model_name,
    triton_address,
    tokenizer: AutoTokenizer,
    triton_request_id: str,
    requests: List[RequestData],
    streamer: RawStreamer,
    start_stream_timeout=None,
    stream_infer_timeout=None,
):
    start_time = time.time()

    model_name = "fastertransformer"
    assert model_name is not None and len(model_name) > 0

    batch_sequences = []
    runtime_top_k_ = []
    input_ids_ = []
    input_lengths_ = []
    request_output_len_ = []
    runtime_top_k_ = []
    runtime_top_p_ = []
    beam_search_diversity_rate_ = []
    temperature_ = []
    len_penalty_ = []
    repetition_penalty_ = []
    random_seed_ = []
    is_return_log_probs_ = []
    beam_width_ = []
    start_id_ = []
    end_id_ = []
    stop_token_ids_ = []
    echo_ = []
    # last output_len of each iteration
    last_output_len_ = []

    request_ids = []
    stopped_list = []  # request stoppoed status
    min_request_time = time.time()
    for request in requests:
        params = request.params
        prompt = params.pop("prompt")
        top_k = params.get("top_k", 0)
        top_p = float(params.get("top_p", 0.7))
        beam_search_diversity_rate = float(
            params.get("beam_search_diversity_rate", 0.0)
        )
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

        # input related variables
        batch_sequences.append(prompt)
        runtime_top_k_.append([top_k])
        runtime_top_p_.append([top_p])
        request_output_len_.append([max_new_tokens])
        beam_search_diversity_rate_.append([beam_search_diversity_rate])
        temperature_.append([temperature])
        len_penalty_.append([len_penalty])
        repetition_penalty_.append([repetition_penalty])
        random_seed_.append([random_seed])
        is_return_log_probs_.append([is_return_log_probs])
        beam_width_.append([beam_width])
        start_id_.append([1])  # <s>
        end_id_.append([2])  # </s>
        echo_.append([echo])
        # output related variables
        last_output_len_.append(0)
        request_ids.append(request.request_id)
        stopped_list.append(False)
        if request.request_time != 0 and request.request_time < min_request_time:
            min_request_time = request.request_time

    batch_size = len(batch_sequences)

    logging.info(
        f"inference: prepare, max_infer_latency: {round(time.time() - min_request_time, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
    )

    # sample: result: {'input_ids': [], 'length': []}
    batch_input_ids = tokenizer(
        batch_sequences,
        padding=True,
        return_length=True,
        return_attention_mask=False,
    )
    # print(f"batch_tokens: {batch_tokens}")
    # sample 'input_ids': [[1, 29871, 2345], [1, 23553, 4434, 42]]
    input_ids_ = batch_input_ids["input_ids"]
    # sample: 'length': [2, 3]:
    for input_length in batch_input_ids["length"]:
        input_lengths_.append([input_length])
    # print(
    #     f"request: {triton_request_id}, input_ids, {input_ids_}, input_length: {input_lengths_}, batch_size: {batch_size}"
    # )
    assert len(input_ids_) == batch_size

    input_ids = np.array(input_ids_, dtype=np.uint32)
    input_lengths = np.array(input_lengths_, dtype=np.uint32)
    request_output_len = np.array(request_output_len_, dtype=np.uint32)
    runtime_top_k = np.array(runtime_top_k_, dtype=np.uint32)
    runtime_top_p = np.array(runtime_top_p_, dtype=np.float32)
    request_output_len = np.array(request_output_len_, dtype=np.uint32)
    beam_search_diversity_rate = np.array(beam_search_diversity_rate_, dtype=np.float32)
    temperature = np.array(temperature_, dtype=np.float32)
    len_penalty = np.array(len_penalty_, dtype=np.float32)
    repetition_penalty = np.array(repetition_penalty_, dtype=np.float32)
    random_seed = np.array(random_seed_, dtype=np.uint64)
    is_return_log_probs = np.array(is_return_log_probs_, dtype=bool)
    beam_width = np.array(beam_width_, dtype=np.uint32)
    start_ids = np.array(start_id_, dtype=np.uint32)
    end_ids = np.array(end_id_, dtype=np.uint32)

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
        prepare_tensor("end_id", end_ids),
    ]
    user_data = UserData()

    first_cost = 0
    total_cost = 0

    # 创建 Triton 客户端
    with InferenceServerClient(url=triton_address, verbose=False) as triton_client:
        infer_start_time = time.time()
        # 发送流式推理请求
        triton_client.start_stream(
            callback=partial(triton_stream_infer_callback, user_data),
            stream_timeout=start_stream_timeout,
        )
        triton_client.async_stream_infer(
            model_name=model_name,
            inputs=inputs_,
            request_id=triton_request_id,
            enable_empty_final_response=True,
            timeout=stream_infer_timeout,
        )

        infer_time_cost = time.time() - infer_start_time
        logging.info(
            f"inference: start, time_cost: {round(infer_time_cost, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
        )

        # 通过max_new_tokens可以控制最多的token数
        process_start_time = time.time()
        for i in range(max_new_tokens):
            process_cost_time = time.time() - process_start_time

            if i % 50 == 0:
                logging.info(
                    f"inference: consume {i+1}/{max_new_tokens}, time_cost: {round(process_cost_time, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
                )

            # TODO add timeout and error handling
            try:
                data_item = user_data._response_queue.get(5)
            except Exception as exc:
                error_message = str(exc)
                error = ErrorResponse(
                    code=ErrorCode.ENGINE_OVERLOADED, message=error_message
                )
                logging.error(
                    f"inference: Infer Timeout, error_message: {error_message}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
                )
                error_ = json.dumps(error.dict()).encode() + b"\0"
                ret_list = [error_ for i in range(batch_size)]
                streamer.put(ret_list)
                break

            if type(data_item) == InferenceServerException:
                error_message = str(data_item)
                debug_details = str(data_item.debug_details)
                logging.error(
                    f"inference: Infer Error, error_message: {error_message}, debug_details: {debug_details}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
                )
                error = ErrorResponse(
                    code=ErrorCode.INTERNAL_ERROR, message=error_message
                )
                error_ = json.dumps(error.dict()).encode() + b"\0"
                ret_list = [error_ for i in range(batch_size)]
                streamer.put(ret_list)
                break
            else:
                response = data_item.get_response()
                if not response.id:
                    # raise ValueError("No response id found. Was a request_id provided?")
                    error_message = "No response id found. Was a request_id provided?"
                    logging.error(
                        f"inference: Data Error, error_message: {error_message}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
                    )
                    error = ErrorResponse(
                        code=ErrorCode.INTERNAL_ERROR, message=error_message
                    )
                    error_ = json.dumps(error.dict()).encode() + b"\0"
                    ret_list = [error_ for i in range(batch_size)]
                    streamer.put(ret_list)
                    break

            # sample 'output_ids': [[[1, 29871, 2345]], [[1, 23553, 4434, 42]]]
            output_ids = data_item.as_numpy("output_ids")
            assert len(output_ids) == batch_size

            ret_list = []
            for batch_idx in range(batch_size):
                stopped = stopped_list[batch_idx]
                request = requests[batch_idx]
                sequence = output_ids[batch_idx][0]
                input_echo_len = input_lengths_[batch_idx][0]
                output_ids_ = sequence
                total_tokens = input_echo_len
                for token in sequence[input_echo_len:]:
                    if token in stop_token_ids:
                        break
                    total_tokens = total_tokens + 1

                prompt = batch_sequences[batch_idx]
                last_output_len = last_output_len_[batch_idx]

                if stopped:
                    ret_list.append(StopIteration)
                    continue

                echo = echo_[batch_idx][0]
                if echo:
                    sequence_new = sequence
                else:
                    sequence_new = sequence[input_echo_len:]

                # print(
                #     f"request: {triton_request_id}, iter: {i+1}/{max_new_tokens}, batch: {batch_idx+1}/{batch_size}, echo: {echo} total_tokens: {total_tokens}, input_echo_len: {input_echo_len}, sequence: {len(sequence)}, sequence_new: {len(sequence_new)}"
                # )

                output_tokens = tokenizer.batch_decode(
                    np.array([sequence_new], dtype=np.uint32),
                    skip_special_tokens=True,
                    spaces_between_special_tokens=False,
                )
                # print(f"output_tokens: {output_tokens}")
                output = output_tokens[0]

                completion_tookens = total_tokens - input_echo_len
                prompt_tokens = input_echo_len
                total_cost = time.time() - start_time
                infer_latency = start_time - request.request_time
                if i == 0:
                    first_cost = time.time() - start_time

                completion_throughout = round(completion_tookens / total_cost, 2)
                ret = {
                    "error_code": 0,
                    "usage": {
                        "infer_latency": round(infer_latency, 4),
                        "first_cost": round(first_cost, 4),
                        "cost": round(total_cost, 4),
                        "prompt_tokens": prompt_tokens,
                        "total_tokens": total_tokens,
                        "completion_tokens": completion_tookens,
                        "completion_througthout": completion_throughout,
                    },
                    "text": output,
                }
                ret_list.append(json.dumps(ret).encode() + b"\0")
                # for early stop usage
                last_output_len_[batch_idx] = total_tokens

                if last_output_len >= total_tokens:
                    # early hit the stop bar for this batch item
                    stopped_list[batch_idx] = True
                    logging.info(
                        f"inference: STOPPED Partial(bs: {batch_idx+1}/{batch_size}), time_cost: {round(time_cost, 4)}, iter: {i+1}/{max_new_tokens}, triton request: {triton_request_id}, http request: {request.request_id}, ret: {ret}"
                    )

            # print(f"request: {triton_request_id}, ret_list: {ret_list}")
            # yield ret_list
            streamer.put(ret_list)

            time_cost = time.time() - infer_start_time
            # Detect final response. Parameters are oneof and we expect bool_param
            if (
                response.parameters.get("triton_final_response") != None
                and response.parameters.get("triton_final_response").bool_param
            ):
                logging.info(
                    f"inference: STOPPED All, time_cost: {round(time_cost, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}, ret_list: {ret_list}"
                )
                break

        streamer.end()

        # release UserData
        user_data = None


# def process_llama_triton_response(
#     idx,
#     tokenizer: AutoTokenizer,
#     request: LlamaTritonRequest,
#     response: LlamaTritonResponse,
#     output_ids: List[int],
#     output_ids_len: int,
#     cum_log_probs: float = None,
#     log_probs: List[float] = None,
# ):
#     request_id = request.request_id
#     prompt = request.prompt
#     prompt_len = len(prompt)
#     request_output_len = request.max_new_tokens
#     input_ids = request.input_ids
#     input_ids_len = request.input_length
#     echo = request.echo
#     stop_token_ids = request.stop_token_ids
#     stop_str = request.stop

#     # find real_output_ids_len by stop_token_ids
#     real_output_ids_len = 0
#     for output_id in output_ids:
#         if output_id in stop_token_ids and real_output_ids_len > input_ids_len:
#             # print(f"real_output_ids_len: {real_output_ids_len}, output_id: {output_id}, stop_token_ids: {stop_token_ids}")
#             # stopped = True
#             break
#         real_output_ids_len += 1

#     completion_tokens = real_output_ids_len - input_ids_len

#     if response.sequence_length == real_output_ids_len:
#         response.stopped = True
#         print(
#             f"request: {request_id}, skip as no new output token found, now: {response.sequence_length}, new: {real_output_ids_len}"
#         )
#         return response

#     print(
#         f"request: {request_id}, echo: {echo}, input_ids_len: {input_ids_len}, real_output_ids_len: {real_output_ids_len}, output_ids_len: {output_ids_len}"
#     )

#     if echo:
#         output_ids_new = output_ids[:real_output_ids_len]
#         rfind_start = prompt_len
#         if request.is_return_log_probs:
#             log_probs_new = log_probs[:real_output_ids_len]
#     else:
#         output_ids_new = output_ids[input_ids_len:real_output_ids_len]
#         rfind_start = 0
#         if request.is_return_log_probs:
#             log_probs_new = log_probs[input_ids_len:real_output_ids_len]

#     # logging.debug(f"echo: {echo}, output_ids_new: {output_ids_new}, output_ids: {output_ids}")

#     output_tokens = tokenizer.decode(
#         np.array(output_ids_new),
#         skip_special_tokens=True,
#         spaces_between_special_tokens=False,
#     )

#     print(f"request: {request_id}, output_tokens:" + output_tokens.replace("\n", "\\n"))

#     stopped = False
#     partially_stopped = False
#     if stop_str:
#         if isinstance(stop_str, str):
#             pos = output_tokens.rfind(stop_str, rfind_start)
#             if pos != -1:
#                 output_tokens = output_tokens[:pos]
#                 stopped = True
#             else:
#                 partially_stopped = partial_stop(output_tokens, stop_str)
#         elif isinstance(stop_str, Iterable):
#             for each_stop in stop_str:
#                 pos = output_tokens.rfind(each_stop, rfind_start)
#                 if pos != -1:
#                     # print(f"each_stop:{json.dumps(each_stop)}, output:{output}")
#                     output_tokens = output_tokens[:pos]
#                     stopped = True
#                     break
#                 else:
#                     partially_stopped = partial_stop(output_tokens, each_stop)
#                     if partially_stopped:
#                         break
#         else:
#             raise ValueError("Invalid stop field type.")

#     time_cost = time.time() - response.request_time

#     if idx == 0:
#         response.usage_info.inital_cost = round(time_cost, 4)
#         response.usage_info.first_cost = round(time_cost, 4)  # TODO deprecated
#     response.usage_info.total_cost = round(time_cost, 4)
#     response.usage_info.cost = round(time_cost, 4)  # TODO deprecated

#     # Prevent yielding partial stop sequence
#     response.partially_stopped = partially_stopped

#     response.output_tokens = output_tokens
#     response.output_ids = output_ids_new
#     response.sequence_length = real_output_ids_len
#     if request.is_return_log_probs:
#         response.cum_log_probs = cum_log_probs
#         response.output_log_probs = log_probs_new

#     # update usage_info
#     usage_info = response.usage_info
#     usage_info.prompt_tokens = input_ids_len
#     usage_info.completion_tokens = completion_tokens
#     usage_info.total_tokens = real_output_ids_len
#     usage_info.prompt_throughout = round(input_ids_len / time_cost, 4)
#     usage_info.completion_throughout = round(completion_tokens / time_cost, 4)
#     usage_info.total_throughout = round(real_output_ids_len / time_cost, 4)
#     response.usage_info = usage_info

#     if stopped:
#         print(f"stopped: {stopped}")
#         response.stopped = stopped

#     # print(
#     #     f"request: {request_id}, process_llama_triton_response, input_ids_len: {input_ids_len}, output_ids_len: {output_ids_len}, cum_log_probs: {response.cum_log_probs}, usage: {response.usage_info}"
#     # )

#     return response


# def generate_stream_batching_real1(
#     model_name,
#     triton_address,
#     tokenizer,
#     requests: List[RequestData],
#     streamer: RawStreamer,
# ):
#     # ) -> AsyncGenerator[List[Union[str, StopIteration]], None]:
#     model_name = model_name
#     triton_address = triton_address
#     batch_size = len(requests)
#     start_time = time.time()
#     triton_request_id = uuid.uuid4().hex

#     triton_requests: List[LlamaTritonRequest] = []
#     triton_responses: List[LlamaTritonResponse] = []
#     request_builder = LlamaTritonRequestBuilder(tokenizer=tokenizer)

#     # TODO add validation for request while enqueue
#     # intial triton requests from request
#     # retrieve info from requests & update data for requests
#     request_ids = []
#     min_request_time = 0
#     for request in requests:
#         http_request_id = request.request_id
#         assert http_request_id != None and len(http_request_id) > 0
#         params = request.params
#         assert params != None

#         request_ids.append(request.request_id)

#         if min_request_time == 0 or request.request_time < min_request_time:
#             min_request_time = request.request_time

#         triton_request = LlamaTritonRequest(
#             request_id=http_request_id,
#             model_name=model_name,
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

#         request_builder.add_request(triton_request)
#         # intialize triton response
#         triton_response = LlamaTritonResponse(
#             request_id=http_request_id,
#             triton_request_id=triton_request_id,
#             request_time=request.request_time,
#         )
#         triton_response.batched_time = time.time()
#         triton_responses.append(triton_response)

#     max_infer_interval = time.time() - min_request_time
#     print(
#         f"[generate_stream_batching:begin] bs: {batch_size}, max_interval: {round(max_infer_interval, 4)}, triton_request: {triton_request_id}, http_requests: {request_ids}, triton server: {triton_address}"
#     )

#     # send stream infer request
#     inputs_ = request_builder.to_triton_inputs()
#     max_output_len = request_builder.max_output_len
#     max_input_len = request_builder.max_input_len
#     is_return_log_prob = request_builder.is_return_log_prob

#     user_data = UserData(time.time(), triton_request_id)

#     # 创建 Triton 客户端
#     with InferenceServerClient(url=triton_address, verbose=False) as triton_client:
#         # TODO update model name in triton worker config
#         model_name = "fastertransformer"

#         triton_client.start_stream(callback=partial(triton_callback, user_data))
#         triton_client.async_stream_infer(
#             model_name=model_name,
#             request_id=triton_request_id,
#             inputs=inputs_,
#             enable_empty_final_response=True,
#         )

#         # max try times as max_new_tokens
#         for idx in range(max_output_len):
#             # retrieve infer result from response queue
#             data_item = user_data._response_queue.get()

#             if type(data_item) == InferenceServerException:
#                 # TODO !!! fail all related requests
#                 raise data_item

#             infer_result: InferResult = data_item
#             response = infer_result.get_response()
#             if not response.id:
#                 # TODO !!! fail all related requests
#                 raise ValueError("No response id found. Was a request_id provided?")
#             assert triton_request_id == response.id

#             stopped = False
#             # Detect final response. Parameters are oneof and we expect bool_param
#             triton_final_response = response.parameters.get("triton_final_response")
#             if triton_final_response != None and triton_final_response.bool_param:
#                 print(f"triton_final_response: {triton_final_response}")
#                 stopped = True

#             # logging.info(f"infer result response: {response}")
#             output_ids_ = infer_result.as_numpy("output_ids")
#             output_ids_ = output_ids_.squeeze(axis=1)
#             output_ids_len_ = infer_result.as_numpy("sequence_length")
#             output_ids_len_ = output_ids_len_.squeeze(axis=1)
#             if is_return_log_prob:
#                 cum_log_probs_ = infer_result.as_numpy("cum_log_probs")
#                 cum_log_probs_ = cum_log_probs_.squeeze(axis=1)
#                 log_probs_ = infer_result.as_numpy("output_log_probs")
#                 log_probs_ = log_probs_.squeeze(axis=1)

#             batched_return_results = []

#             for batch_idx in range(batch_size):
#                 # request_data = requests[batch_idx]
#                 # assert type(request_data) == RequestData
#                 # triton_request = triton_requests[batch_idx]
#                 # assert type(triton_request) == LlamaTritonRequest
#                 triton_response = triton_responses[batch_idx]
#                 # triton_response.request_id = triton_request.request_id
#                 # triton_response.triton_request_id = triton_request_id

#                 if is_return_log_prob:
#                     cum_log_probs_batch = cum_log_probs_[batch_idx]
#                     log_probs_batch = log_probs_[batch_idx]
#                     print(
#                         f"[generate_stream_batching:infer] infer result - {idx+1}/{max_output_len}, bs: {batch_idx+1}/{batch_size}, http request: {triton_request.request_id}, request: {triton_request_id}shapes: {output_ids_.shape}, {output_ids_len_.shape}, {cum_log_probs_.shape}, {log_probs_.shape}"
#                     )
#                 else:
#                     cum_log_probs_batch = None
#                     log_probs_batch = None
#                     print(
#                         f"[generate_stream_batching:infer] infer result - {idx+1}/{max_output_len}, bs: {batch_idx+1}/{batch_size}, http request: {triton_request.request_id}, request: {triton_request_id}, shapes: {output_ids_.shape}, {output_ids_len_.shape}, {cum_log_probs_batch}, {log_probs_batch}"
#                     )

#                 # print(triton_response)
#                 if triton_response.stopped:
#                     print(
#                         f"[generate_stream_batching:infer] skip as stopped, {idx+1}/{max_output_len}, bs: {batch_idx+1}/{batch_size}, http request: {triton_request.request_id}, request: {triton_request_id}"
#                     )
#                     batched_return_results.append(StopIteration)
#                     continue

#                 triton_response = process_llama_triton_response(
#                     idx=idx,
#                     tokenizer=tokenizer,
#                     request=triton_request,
#                     response=triton_response,
#                     output_ids=output_ids_[batch_idx],
#                     output_ids_len=output_ids_len_[batch_idx],
#                     cum_log_probs=cum_log_probs_batch,
#                     log_probs=log_probs_batch,
#                 )

#                 # Finish stream event, which contains finish reason
#                 if idx == triton_request.max_new_tokens - 1:
#                     finish_reason = "length"
#                     triton_response.stopped = True
#                 elif stopped:
#                     finish_reason = "stop"
#                     triton_response.stopped = True
#                 else:
#                     finish_reason = None
#                 triton_response.finish_reason = finish_reason

#                 triton_responses[batch_idx] = triton_response

#                 return_result = {
#                     "error_code": 0,
#                     "text": triton_response.output_tokens,
#                     "idx": idx,
#                     "stopped": triton_response.stopped,
#                     "finish_reason": triton_response.finish_reason,
#                     "stopped": triton_response.stopped,
#                     "partially_stopped": triton_response.partially_stopped,
#                     # "request": request_data.dict(),
#                     "usage": triton_response.usage_info.dict(),
#                 }
#                 return_result_ = json.dumps(return_result).encode() + b"\0"
#                 batched_return_results.append(return_result_)

#                 time_cost = time.time() - triton_response.request_time
#                 if idx % 1 == 0:
#                     print(
#                         f"[generate_stream_batching:infer] partial {idx+1}/{max_output_len}, bs: {batch_idx+1}/{batch_size}, time_cost: {round(time_cost, 4)}, http request: {request.request_id}, request: {triton_request_id}"
#                     )
#                 if triton_response.stopped:
#                     print(
#                         f"[generate_stream_batching:infer] stopped {idx+1}/{max_output_len}, bs: {batch_idx+1}/{batch_size}, time_cost: {round(time_cost, 4)}, http request: {request.request_id}, request: {triton_request_id}"
#                     )
#             # print(
#             #     f"[generate_stream:infer] partial {idx+1}/{max_output_len}, result: {batched_return_results}"
#             # )

#             if len(batched_return_results) != batch_size:
#                 print(
#                     f"[generate_stream_batching:infer] error in {idx+1}/{max_output_len}, batch size: {batch_size}, http requests: {requests}, results: {batched_return_results}"
#                 )

#             # if batch_size == 1:
#             #     yield batched_return_results[0]
#             # else:
#             #     yield batched_return_results

#             streamer.put(batched_return_results)
#             # yield batched_return_results
#             # await asyncio.sleep(0.001)

#             time_cost = time.time() - start_time
#             if stopped:
#                 print(
#                     f"[generate_stream_batching:infer] stopped {idx+1}/{max_output_len}, time_cost: {round(time_cost, 4)}, request: {request.request_id}"
#                 )
#                 break

#         # TODO
#         streamer.end()
#         # yield StopIteration
#         time_cost = time.time() - start_time
#         print(
#             f"[generate_stream_batching:infer] all stop, time_cost: {round(time_cost, 4)}, triton_request: {triton_request_id}, requests: {request_ids}"
#         )

# TODO move to config file
logging_config = {
    "level": logging.INFO,
    "format": "%(asctime)s\t%(levelname)s %(filename)s:%(lineno)s -- %(message)s",
}


class TritonInferWorkerBase(ABC):
    def __init__(
        self,
        max_infer_instance: int,
        redis_host: str,
        redis_port: int,
        redis_db: int,
        redis_key_concurrency_infer_count: str,
        redis_key_concurrency_infer_count_expire: int,
    ) -> None:
        logging.basicConfig(**logging_config)

        self.loop = asyncio.get_running_loop()
        self._metrics_batch_size = Gauge("triton_infer_worker_batch_size")
        self._metrics_infer_start_count = Counter(
            "triton_infer_worker_infer_start_count"
        )
        self._metrics_infer_end_count = Counter("triton_infer_worker_infer_end_count")
        self._metrics_infer_latency = Gauge("triton_infer_worker_infer_latency")
        self._metrics_initial_cost = Gauge("triton_infer_worker_initial_cost")
        self._metrics_total_cost = Gauge("triton_infer_worker_total_cost")
        self._metrics_batch_infer_cost = Gauge("triton_infer_worker_batch_infer_cost")
        self._metrics_prompt_tokens = Gauge("triton_infer_worker_prompt_tokens")
        self._metrics_completion_tokens = Gauge("triton_infer_worker_completion_tokens")
        self._metrics_completion_througthout = Gauge(
            "triton_infer_worker_completion_througthout"
        )
        self._metrics_infer_inference_failure = Counter(
            "triton_infer_inference_failure",
            tag_keys=("reason",),
        )

        self.max_infer_instance = max_infer_instance
        self.redis_host = redis_host
        self.redis_port = redis_port
        self.redis_db = redis_db
        self.redis_key_concurrency_infer_count = redis_key_concurrency_infer_count
        self.redis_key_concurrency_infer_count_expire = (
            redis_key_concurrency_infer_count_expire
        )

    @abstractmethod
    async def generate_stream_batch_real(
        self,
        triton_request_id: str,
        requests: List[RequestData],
        streamer: RawStreamer,
        stream_start_timeout_s: float,
        stream_infer_timeout_s: float,
    ):
        pass

    async def generate_stream_batch(
        self,
        # model_name,
        triton_request_id: str,
        requests: List[RequestData],
        stream_start_timeout_s: float,
        stream_infer_timeout: float,
    ):
        # streamer = RawStreamer()
        # self.loop.run_in_executor(None, self.generate_stream_batch_real, triton_request_id, requests, streamer, start_stream_timeout, stream_infer_timeout)
        # async for item in self.consume_streamer(streamer):
        #     yield item

        # release streamer
        streamer = None
        redis_client = None
        try:
            redis_client = redis.Redis(
                host=self.redis_host, port=self.redis_port, db=self.redis_db
            )
            await redis_client.zadd(
                name=self.redis_key_concurrency_infer_count,
                mapping={triton_request_id: int(time.time())},
            )
            await redis_client.expire(
                name=self.redis_key_concurrency_infer_count,
                time=self.redis_key_concurrency_infer_count_expire,
            )
            concurrency_infer_count = await redis_client.zcount(
                name=self.redis_key_concurrency_infer_count,
                min=int(time.time() - WORKER_API_TIMEOUT),
                max=NumericFilter.INF,
            )
            if concurrency_infer_count >= self.max_infer_instance:
                logging.warning(
                    f"generate_stream_batch_real - engine overloaded, threshold: {self.max_infer_instance}, current: {concurrency_infer_count}, batch_id: {triton_request_id}"
                )
        except Exception as exc:
            # redis failure don't block inference
            logging.error(
                f"generate_stream_batch_real - redis increase exception, batch_id: {triton_request_id}, error: {str(exc)}",
                exc_info=exc,
            )

        try:
            generator = self.generate_stream_batch_real(
                triton_request_id=triton_request_id,
                requests=requests,
                streamer=streamer,
                stream_start_timeout_s=stream_start_timeout_s,
                stream_infer_timeout_s=stream_infer_timeout,
            )
            async for item in generator:
                yield item

        except Exception as exc:
            # redis failure don't block inference
            logging.error(
                f"generate_stream_batch_real exception, batch_id: {triton_request_id}, error: {str(exc)}",
                exc_info=exc,
            )
            raise exc

        finally:
            if redis_client is not None:
                try:
                    await redis_client.zremrangebyscore(
                        name=self.redis_key_concurrency_infer_count,
                        min=NumericFilter.NEG_INF,
                        max=int(time.time() - WORKER_API_TIMEOUT),
                    )
                    await redis_client.zrem(
                        self.redis_key_concurrency_infer_count,
                        triton_request_id,
                    )

                    await redis_client.aclose()
                except Exception as exc:
                    # redis failure don't block inference
                    logging.error(
                        f"generate_stream_batch_real - redis decrease exception, batch_id: {triton_request_id}, error: {str(exc)}",
                        exc_info=exc,
                    )


@serve.deployment(
    name="TritonInferWorkerMock",
    ray_actor_options={"num_cpus": 1},
)
class TritonInferWorkerMock(TritonInferWorkerBase):
    def __init__(
        self,
        max_infer_instance: int,
        redis_host: str,
        redis_port: int,
        redis_db: int,
        redis_key_concurrency_infer_count: str,
        redis_key_concurrency_infer_count_expire: int,
    ) -> None:
        print("=" * 20 + " WARNNING: USING MOCK WORKER " + "=" * 20)
        super().__init__(
            max_infer_instance=max_infer_instance,
            redis_host=redis_host,
            redis_port=redis_port,
            redis_db=redis_db,
            redis_key_concurrency_infer_count=redis_key_concurrency_infer_count,
            redis_key_concurrency_infer_count_expire=redis_key_concurrency_infer_count_expire,
        )

        self._fake = Faker(["zh_CN"])

    async def consume_streamer(self, streamer: RawStreamer):
        while True:
            try:
                for infer_result in streamer:
                    # logging.info(f"Yielding infer_result: {infer_result}")
                    yield infer_result
                break
            except Empty:
                await asyncio.sleep(0.001)

    async def generate_stream_batch_real(
        self,
        triton_request_id: str,
        requests: List[RequestData],
        streamer: RawStreamer,
        stream_start_timeout_s: float,
        stream_infer_timeout_s: float,
    ):
        start_time = time.time()
        batch_size = len(requests)
        request_stopped_list = []
        request_duration_list = []
        max_tokens_num = 0

        import random

        duration_default = random.choice([5, 10, 15])

        min_request_time = time.time()
        for i, request in enumerate(requests):
            queue_cost = round(time.time() - request.request_time, 4)
            requests[i].queue_cost = queue_cost
            request_stopped_list.append(False)
            duration = request.params.get("seconds", duration_default)
            request_duration_list.append(duration)
            if duration > max_tokens_num:
                max_tokens_num = duration

            if request.request_time != 0 and request.request_time < min_request_time:
                min_request_time = request.request_time

        infer_latency = time.time() - min_request_time
        self._metrics_infer_latency.set(round(infer_latency, 4))

        batch_results = ["" for i in range(batch_size)]

        # metric to stats infer start
        self._metrics_infer_start_count.inc()

        for iter_idx in range(max_tokens_num):
            ####################
            ##### block job ####
            await asyncio.sleep(1)
            # time.sleep(1)
            ####################

            time_cost = time.time() - start_time
            logging.info(
                f"[do_infer:iter_begin-{iter_idx +1}/{max_tokens_num}] batch_id: {triton_request_id}, bs: {batch_size}, time_cost: {round(time_cost, 4)}"
            )

            ret_results = []
            for batch_idx, result in enumerate(range(batch_size)):
                completion_throughout_real = random.randint(15, 35)
                request = requests[batch_idx]
                request_stopped = request_stopped_list[batch_idx]
                request_duration = request_duration_list[batch_idx]
                batch_result = batch_results[batch_idx]

                if request_stopped:
                    ret_results.append(StopAsyncIteration)
                    continue

                full_cost = time.time() - request.request_time
                if iter_idx == 0:
                    request.initial_cost = round(full_cost, 4)
                    batch_result = f"batch_id: {triton_request_id}, bs: {batch_idx}/{batch_size}, duration: {request_duration} "
                    self._metrics_initial_cost.set(round(full_cost, 4))

                if iter_idx + 1 >= max_tokens_num or iter_idx + 1 >= request_duration:
                    request_stopped_list[batch_idx] = True
                    request_stopped = True

                request.infer_cost = round(full_cost - request.queue_cost, 4)
                request.full_cost = round(full_cost, 4)
                fake_text_len = max(int(completion_throughout_real), 5)
                fake_text = self._fake.text(max_nb_chars=fake_text_len)
                batch_result += f"iter: {iter_idx + 1}/{max_tokens_num}, queue_cost: {request.queue_cost}, infer_cost: {request.infer_cost}, full_cost: {request.full_cost}, text: {fake_text}"

                prompt = request.params.get("prompt")
                prompt_tokens = len(prompt)
                completion_tokens = len(batch_result)
                completion_throughout = round(completion_tokens / full_cost, 4)
                result = {
                    "error_code": 0,
                    "batch_id": triton_request_id,
                    "iter_idx": f"{iter_idx + 1}/{max_tokens_num}",
                    "batch_idx": f"{batch_idx + 1}/{batch_size}",
                    "duration": request_duration,
                    "queue_cost": request.queue_cost,
                    "infer_cost": request.infer_cost,
                    "full_cost": request.full_cost,
                    "text": batch_result,
                    "usage": {
                        "prompt_tokens": prompt_tokens,
                        "total_tokens": prompt_tokens + len(batch_result),
                        "completion_tokens": completion_tokens,
                    },
                }
                result_str = json.dumps(result, ensure_ascii=True) + "\n"
                ret_results.append(result_str)

                requests[batch_idx] = request
                batch_results[batch_idx] = batch_result

                if request_stopped:
                    self._metrics_batch_size.set(batch_size)
                    self._metrics_total_cost.set(round(full_cost, 4))
                    self._metrics_prompt_tokens.set(prompt_tokens)
                    self._metrics_completion_tokens.set(completion_tokens)
                    self._metrics_completion_througthout.set(completion_throughout)

            time_cost = time.time() - start_time
            logging.debug(
                f"[do_infer:iter_end-{iter_idx +1}/{max_tokens_num}] batch_id: {triton_request_id}, bs: {batch_size}, time_cost: {round(time_cost, 4)}, ret_results({len(ret_results)}): {ret_results}"
            )

            yield ret_results
            # await results_queue.put_async(ret_results)
        # streamer.end()

        # metric to stats for infer end
        self._metrics_infer_end_count.inc()
        self._metrics_batch_infer_cost.set(round(time.time() - start_time, 4))


@serve.deployment(
    name="TritonInferWorker",
    ray_actor_options={"num_cpus": 1},
)
class TritonInferWorker(TritonInferWorkerBase):
    def __init__(
        self,
        max_infer_instance: int,
        triton_address: str,
        model_name: str,
        model_path: str,
        redis_host: str,
        redis_port: int,
        redis_db: int,
        redis_key_concurrency_infer_count: str,
        redis_key_concurrency_infer_count_expire: int,
    ) -> None:
        super().__init__(
            max_infer_instance=max_infer_instance,
            redis_host=redis_host,
            redis_port=redis_port,
            redis_db=redis_db,
            redis_key_concurrency_infer_count=redis_key_concurrency_infer_count,
            redis_key_concurrency_infer_count_expire=redis_key_concurrency_infer_count_expire,
        )

        self.triton_address = triton_address
        self.model_name = model_name
        self.model_path = model_path

        logging.info(
            f"TritonInferWorker Start: triton_address: {self.triton_address}, model_name: {self.model_name}, model_path: {self.model_path}, "
            f"redis_host: {self.redis_host}, redis_port: {self.redis_port}, redis_db: {self.redis_db}, "
            f"redis_key_concurrency_infer_count: {self.redis_key_concurrency_infer_count}, redis_key_concurrency_infer_count_expire: {self.redis_key_concurrency_infer_count_expire}"
        )
        tokenizer = AutoTokenizer.from_pretrained(self.model_path, use_fast=False)
        tokenizer.pad_token = tokenizer.eos_token
        tokenizer.pad_token_id = tokenizer.eos_token_id
        self.tokenizer = tokenizer
        logging.info(
            f"TritonInferWorker tokenizer - bos_token: {tokenizer.bos_token_id}, {tokenizer.bos_token}, eos_token: {tokenizer.eos_token_id}, {tokenizer.eos_token}, pad_token: {tokenizer.pad_token_id}, {tokenizer.pad_token}"
        )

    async def consume_streamer(self, streamer: RawStreamer):
        while True:
            try:
                for infer_result in streamer:
                    # logging.info(f"Yielding infer_result: {infer_result}")
                    yield infer_result
                break
            except Empty:
                await asyncio.sleep(0.001)

    async def generate_stream_batch_real(
        self,
        triton_request_id: str,
        requests: List[RequestData],
        streamer: RawStreamer,
        stream_start_timeout_s: float,
        stream_infer_timeout_s: float,
    ):
        start_time = time.time()

        model_name = "fastertransformer"
        assert model_name is not None and len(model_name) > 0

        triton_address = self.triton_address
        tokenizer = self.tokenizer

        batch_sequences = []
        runtime_top_k_ = []
        input_ids_ = []
        input_lengths_ = []
        request_output_len_ = []
        runtime_top_k_ = []
        runtime_top_p_ = []
        beam_search_diversity_rate_ = []
        temperature_ = []
        len_penalty_ = []
        repetition_penalty_ = []
        random_seed_ = []
        is_return_log_probs_ = []
        beam_width_ = []
        start_id_ = []
        end_id_ = []
        stop_token_ids_ = []
        echo_ = []
        # last output_len of each iteration
        last_output_len_ = []

        request_ids = []
        stopped_list = []  # request stoppoed status
        min_request_time = time.time()
        for request in requests:
            params = request.params
            prompt = params.pop("prompt")
            top_k = params.get("top_k", 0)
            top_p = float(params.get("top_p", 0.7))
            beam_search_diversity_rate = float(
                params.get("beam_search_diversity_rate", 0.0)
            )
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

            # input related variables
            batch_sequences.append(prompt)
            runtime_top_k_.append([top_k])
            runtime_top_p_.append([top_p])
            request_output_len_.append([max_new_tokens])
            beam_search_diversity_rate_.append([beam_search_diversity_rate])
            temperature_.append([temperature])
            len_penalty_.append([len_penalty])
            repetition_penalty_.append([repetition_penalty])
            random_seed_.append([random_seed])
            is_return_log_probs_.append([is_return_log_probs])
            beam_width_.append([beam_width])
            start_id_.append([self.tokenizer.bos_token_id])  # <s>
            end_id_.append([self.tokenizer.eos_token_id])  # </s>
            echo_.append([echo])
            # output related variables
            last_output_len_.append(0)
            request_ids.append(request.request_id)
            stopped_list.append(False)
            if request.request_time != 0 and request.request_time < min_request_time:
                min_request_time = request.request_time

        infer_latency = time.time() - min_request_time
        self._metrics_infer_latency.set(round(infer_latency, 4))

        batch_size = len(batch_sequences)

        logging.info(
            f"inference: prepare, max_infer_latency: {round(time.time() - min_request_time, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
        )

        # sample: result: {'input_ids': [], 'length': []}
        batch_input_ids = tokenizer(
            batch_sequences,
            padding=True,
            return_length=True,
            return_attention_mask=False,
        )
        # print(f"batch_tokens: {batch_tokens}")
        # sample 'input_ids': [[1, 29871, 2345], [1, 23553, 4434, 42]]
        input_ids_ = batch_input_ids["input_ids"]
        # sample: 'length': [2, 3]:
        for input_length in batch_input_ids["length"]:
            input_lengths_.append([input_length])
        # print(
        #     f"request: {triton_request_id}, input_ids, {input_ids_}, input_length: {input_lengths_}, batch_size: {batch_size}"
        # )
        assert len(input_ids_) == batch_size

        input_ids = np.array(input_ids_, dtype=np.uint32)
        input_lengths = np.array(input_lengths_, dtype=np.uint32)
        request_output_len = np.array(request_output_len_, dtype=np.uint32)
        runtime_top_k = np.array(runtime_top_k_, dtype=np.uint32)
        runtime_top_p = np.array(runtime_top_p_, dtype=np.float32)
        request_output_len = np.array(request_output_len_, dtype=np.uint32)
        beam_search_diversity_rate = np.array(
            beam_search_diversity_rate_, dtype=np.float32
        )
        temperature = np.array(temperature_, dtype=np.float32)
        len_penalty = np.array(len_penalty_, dtype=np.float32)
        repetition_penalty = np.array(repetition_penalty_, dtype=np.float32)
        random_seed = np.array(random_seed_, dtype=np.uint64)
        is_return_log_probs = np.array(is_return_log_probs_, dtype=bool)
        beam_width = np.array(beam_width_, dtype=np.uint32)
        start_ids = np.array(start_id_, dtype=np.uint32)
        end_ids = np.array(end_id_, dtype=np.uint32)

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
            prepare_tensor("end_id", end_ids),
        ]

        # user_data = UserData()
        results_queue = asyncio.Queue()

        first_cost = 0
        total_cost = 0

        def _infer_callback(
            results_queue: asyncio.Queue,
            result: InferResult,
            error: InferenceServerException,
        ):
            if error:
                # user_data._response_queue.put(error)
                # self.loop.call_soon_threadsafe(results_queue.put, error)
                logging.error(f"Triton infer result error: {error}")
                asyncio.run_coroutine_threadsafe(results_queue.put(error), self.loop)
                # raise (error)
            else:
                # user_data._response_queue.put(result)
                # self.loop.call_soon_threadsafe(results_queue.put, result)
                asyncio.run_coroutine_threadsafe(results_queue.put(result), self.loop)

        # metric to stats infer start
        self._metrics_infer_start_count.inc()

        # 创建 Triton 客户端
        with InferenceServerClient(url=triton_address, verbose=False) as triton_client:
            infer_start_time = time.time()
            # 发送流式推理请求
            triton_client.start_stream(
                callback=partial(_infer_callback, results_queue),
                stream_timeout=WORKER_API_TIMEOUT,
            )
            triton_client.async_stream_infer(
                model_name=model_name,
                inputs=inputs_,
                request_id=triton_request_id,
                enable_empty_final_response=True,
                timeout=int(WORKER_API_TIMEOUT * 1000 * 1000),  # microsecond
            )

            infer_time_cost = time.time() - infer_start_time
            logging.info(
                f"inference: start, time_cost: {round(infer_time_cost, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
            )

            # 通过max_new_tokens可以控制最多的token数
            all_stopped = False
            process_start_time = time.time()
            for i in range(max_new_tokens):
                process_cost_time = time.time() - process_start_time

                if i % 50 == 0:
                    logging.info(
                        f"inference: consume {i+1}/{max_new_tokens}, time_cost: {round(process_cost_time, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
                    )

                # TODO add timeout and error handling
                try:
                    # data_item = user_data._response_queue.get(4)
                    data_item = await asyncio.wait_for(
                        results_queue.get(), stream_infer_timeout_s
                    )
                # except asyncio.TimeoutError:
                except Exception as exc:
                    # track inference failure metrics: results_queue.get() timeout
                    self._metrics_infer_inference_failure.inc(
                        tags={"reason": "get_result_timeout"}
                    )

                    error_message = str(exc)
                    error = ErrorResponse(
                        code=ErrorCode.ENGINE_OVERLOADED, message=error_message
                    )
                    logging.error(
                        f"inference: Infer error ({exc.__class__.__name__}), error_message: {error_message}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
                    )
                    error_ = json.dumps(error.dict()) + "\n"
                    ret_list = [error_ for i in range(batch_size)]
                    # streamer.put(ret_list)
                    yield ret_list
                    break

                if type(data_item) == InferenceServerException:
                    # track inference failure metrics: InferenceServerException
                    self._metrics_infer_inference_failure.inc(
                        tags={"reason": f"triton_server_exception"}
                    )

                    error_message = str(data_item)
                    debug_details = str(data_item.debug_details)
                    logging.error(
                        f"inference: Infer Error, error_message: {error_message}, debug_details: {debug_details}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
                    )
                    error = ErrorResponse(
                        code=ErrorCode.INTERNAL_ERROR, message=error_message
                    )
                    error_ = json.dumps(error.dict()) + "\n"
                    ret_list = [error_ for i in range(batch_size)]
                    # streamer.put(ret_list)
                    yield ret_list
                    break
                else:
                    response = data_item.get_response()
                    if not response.id:
                        # track inference failure metrics: no_response_id
                        self._metrics_infer_inference_failure.inc(
                            tags={"reason": "no_response_id"}
                        )

                        # raise ValueError("No response id found. Was a request_id provided?")
                        error_message = (
                            "No response id found. Was a request_id provided?"
                        )
                        logging.error(
                            f"inference: Data Error, error_message: {error_message}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
                        )
                        error = ErrorResponse(
                            code=ErrorCode.INTERNAL_ERROR, message=error_message
                        )
                        error_ = json.dumps(error.dict()) + "\n"
                        ret_list = [error_ for i in range(batch_size)]
                        # streamer.put(ret_list)
                        yield ret_list
                        break

                # sample 'output_ids': [[[1, 29871, 2345]], [[1, 23553, 4434, 42]]]
                output_ids = data_item.as_numpy("output_ids")
                assert len(output_ids) == batch_size

                if (
                    response.parameters.get("triton_final_response") != None
                    and response.parameters.get("triton_final_response").bool_param
                ):
                    all_stopped = True

                ret_list = []
                for batch_idx in range(batch_size):
                    stopped = stopped_list[batch_idx]
                    request = requests[batch_idx]
                    sequence = output_ids[batch_idx][0]
                    input_echo_len = input_lengths_[batch_idx][0]
                    output_ids_ = sequence
                    total_tokens = input_echo_len
                    for token in sequence[input_echo_len:]:
                        if token in stop_token_ids:
                            break
                        total_tokens = total_tokens + 1

                    prompt = batch_sequences[batch_idx]
                    last_output_len = last_output_len_[batch_idx]

                    if stopped:
                        ret_list.append(StopAsyncIteration)
                        continue

                    echo = echo_[batch_idx][0]
                    if echo:
                        sequence_new = sequence
                    else:
                        sequence_new = sequence[input_echo_len:]

                    # print(
                    #     f"request: {triton_request_id}, iter: {i+1}/{max_new_tokens}, batch: {batch_idx+1}/{batch_size}, echo: {echo} total_tokens: {total_tokens}, input_echo_len: {input_echo_len}, sequence: {len(sequence)}, sequence_new: {len(sequence_new)}"
                    # )

                    output_tokens = tokenizer.batch_decode(
                        np.array([sequence_new], dtype=np.uint32),
                        skip_special_tokens=True,
                        spaces_between_special_tokens=False,
                    )
                    # print(f"output_tokens: {output_tokens}")
                    output = output_tokens[0]

                    completion_tokens = total_tokens - input_echo_len
                    prompt_tokens = input_echo_len
                    total_cost = time.time() - start_time
                    infer_latency = start_time - request.request_time
                    if i == 0:
                        first_cost = time.time() - request.request_time
                        self._metrics_initial_cost.set(round(first_cost, 4))

                    completion_throughout = round(completion_tokens / total_cost, 2)

                    ret = {
                        "error_code": 0,
                        "usage": {
                            "infer_latency": round(infer_latency, 4),
                            "first_cost": round(first_cost, 4),
                            "cost": round(total_cost, 4),
                            "prompt_tokens": prompt_tokens,
                            "total_tokens": total_tokens,
                            "completion_tokens": completion_tokens,
                            "completion_througthout": completion_throughout,
                        },
                        "text": output,
                    }
                    ret_list.append(json.dumps(ret, ensure_ascii=True) + "\n")
                    # for early stop usage
                    last_output_len_[batch_idx] = total_tokens

                    if all_stopped or last_output_len >= total_tokens:
                        self._metrics_batch_size.set(batch_size)
                        self._metrics_total_cost.set(round(total_cost, 4))
                        self._metrics_prompt_tokens.set(prompt_tokens)
                        self._metrics_completion_tokens.set(completion_tokens)
                        self._metrics_completion_througthout.set(completion_throughout)
                        # early hit the stop bar for this batch item
                        stopped_list[batch_idx] = True
                        logging.info(
                            f"inference: STOPPED Partial(bs: {batch_idx+1}/{batch_size}), total_cost: {round(total_cost, 4)}, iter: {i+1}/{max_new_tokens}, triton request: {triton_request_id}, http request: {request.request_id}, ret: {ret}"
                        )

                # print(f"request: {triton_request_id}, ret_list: {ret_list}")
                # streamer.put(ret_list)
                yield ret_list

                time_cost = time.time() - infer_start_time
                # Detect final response. Parameters are oneof and we expect bool_param
                if all_stopped:
                    logging.info(
                        f"inference: STOPPED All, time_cost: {round(time_cost, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}, ret_list: {len(ret_list)}"
                    )
                    break

            # streamer.end()

        # release UserData
        # user_data = None
        results_queue = None

        # metric to stats for infer end
        self._metrics_infer_end_count.inc()
        self._metrics_batch_infer_cost.set(round(time.time() - start_time, 4))


@serve.deployment(
    name="TritonInferBatcher",
    ray_actor_options={"num_cpus": 1},
)
class TritonInferBatcher:
    def __init__(
        self,
        max_infer_instance: int,
        max_batch_size: int,
        batch_wait_timeout_s: int,
        batch_request_timeout_s: int,
        infer_worker: TritonInferWorker,
    ) -> None:
        logging.basicConfig(**logging_config)

        self.loop = asyncio.get_running_loop()
        self.max_infer_instance = max_infer_instance
        self.max_batch_size = max_batch_size
        self.batch_wait_timeout_s = batch_wait_timeout_s
        self.batch_request_timeout_s = batch_request_timeout_s

        logging.info(
            f"TritonInferBatcher Start: max_infer_instance: {self.max_infer_instance}, max_batch_size: {self.max_batch_size}, batch_wait_timeout_s: {self.batch_wait_timeout_s}, batch_request_timeout_s: {self.batch_request_timeout_s}"
        )
        self.infer_worker: DeploymentHandle = infer_worker.options(
            # Must set `stream=True` on the handle, then the output will be a
            # response generator.
            stream=True,
            use_new_handle_api=True,
        )

        self._metrics_triton_batcher_max_infer_instance = Gauge(
            "triton_infer_batcher_max_infer_instance",
        )
        self._metrics_triton_batcher_max_batch_size = Gauge(
            "triton_infer_batcher_max_batch_size",
        )
        self._metrics_triton_batcher_batch_wait_timeout = Gauge(
            "triton_infer_batcher_batch_wait_timeout",
        )
        self._metrics_triton_batcher_batch_request_timeout = Gauge(
            "triton_infer_batcher_batch_request_timeout",
        )

        self._metrics_triton_batcher_max_infer_instance.set(max_infer_instance)
        self._metrics_triton_batcher_max_batch_size.set(max_batch_size)
        self._metrics_triton_batcher_batch_wait_timeout.set(batch_wait_timeout_s)
        self._metrics_triton_batcher_batch_request_timeout.set(batch_request_timeout_s)

        async def _handle_batch_func(
            requests: List[RequestData],
        ) -> AsyncGenerator[Union[str, StopIteration, StopAsyncIteration], None]:
            batch_size = len(requests)
            start_time = time.time()
            request_ids = []
            for request in requests:
                request_ids.append(request.request_id)

            # streamer = RawStreamer(0.001)
            stream_start_timeout_s = self.batch_wait_timeout_s + 1.0
            stream_infer_timeout_s = 4
            # 生成一个随机的UUID
            triton_request_id = uuid.uuid4().hex
            time_cost = time.time() - start_time
            logging.info(
                f"batching_handler: Prepared, time_cost: {round(time_cost, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
            )

            # Response generator can be used in an `async for` block.
            generator: DeploymentResponseGenerator = self.infer_worker.generate_stream_batch.remote(
                triton_request_id,
                requests,
                # streamer,
                stream_start_timeout_s,
                stream_infer_timeout_s,
            )

            async for data in generator:
                yield data
                await asyncio.sleep(0.001)

            # generate_stream_batch(
            #     self.model_name,
            #     self.triton_address,
            #     tokenizer,
            #     triton_request_id,
            #     requests,
            #     streamer,
            #     stream_start_timeout_s,
            #     stream_infer_timeout_s,
            # )

            # await self.infer_actor.generate_stream_batch.remote(
            #     triton_request_id,
            #     requests,
            #     streamer,
            #     stream_start_timeout_s,
            #     stream_infer_timeout_s,
            # )

            # print("gogogog [_handle_batch_func] comsume streamer")
            # async for decoded_token_batch in consume_streamer(streamer):
            # async for decoded_token_batch in generator:
            #     # time_cost = time.time() - start_time
            #     # print(
            #     #     f"[api_generate_stream_batch] consume, time cost: {round(time_cost, 4)}, data: {decoded_token_batch}"
            #     # )
            #     yield decoded_token_batch
            #     await asyncio.sleep(0.001)

            time_cost = time.time() - start_time
            logging.info(
                f"batching_handler: Done, time_cost: {round(time_cost, 4)}, triton request: {triton_request_id}, {len(request_ids)} http requests: {request_ids}"
            )

            # release RawStreamer
            streamer = None

            # with concurrent.futures.ThreadPoolExecutor() as pool:
            #     result = self.loop.run_in_executor(
            #         pool,
            #         generate_stream_batch_gate,
            #         self.model_name,
            #         self.triton_address,
            #         self.worker.tokenizer,
            #         triton_request_id,
            #         requests,
            #         streamer,
            #         start_stream_timeout,
            #         stream_infer_timeout,
            #     )
            #     print("custom thread pool - generate_stream_batch", result)

            #     # TODO error handling
            #     # def callback(future):
            #     #     if result.exception(): #your long thing had an exception
            #     #         # do something with future.exception()
            #     #         streamer.put()

            #     # result.add_done_callback(callback)

            #     # print("gogogog [_handle_batch_func] comsume streamer")
            #     async for decoded_token_batch in consume_streamer(streamer):
            #         # time_cost = time.time() - start_time
            #         # print(
            #         #     f"[api_generate_stream_batch] consume, time cost: {round(time_cost, 4)}, data: {decoded_token_batch}"
            #         # )
            #         yield decoded_token_batch
            #         await asyncio.sleep(0.001)

        self.lazy_batch_queue_wrapper = _LazyBatchQueueWrapper(
            self.max_batch_size,
            self.batch_wait_timeout_s,
            self.batch_request_timeout_s,
            _handle_batch_func,  # used for _BatchQueue2 init()
            _BatchQueue2,
        )

        # End __init__()

    async def generate_stream_batching_manual(
        self, request: RequestData
    ) -> AsyncGenerator[Union[str, StopIteration, StopAsyncIteration], None]:
        ########################################################################
        from dataclasses import dataclass
        from inspect import isasyncgenfunction, iscoroutinefunction
        from typing import Any, Callable, Iterable, List, Optional, Tuple

        from ray._private.utils import get_or_create_event_loop
        from ray.serve.exceptions import RayServeException

        async def enqueue_request(
            request_data: RequestData,
            batch_queue: _BatchQueue2,
            new_max_batch_size,
            new_batch_wait_timeout_s,
            new_request_timeout_s,
        ) -> asyncio.Future:
            interval = time.time() - request_data.request_time
            logging.info(
                f"vvvv-0 [enqueue_request()], request: {request_data.request_id}, interval: {round(interval, 4)}"
            )
            # batch_queue = lazy_batch_queue_wrapper.queue

            # Magic batch_queue_object attributes that can be used to change the
            # batch queue attributes on the fly.
            # This is purposefully undocumented for now while we figure out
            # the best API.
            batch_queue.max_batch_size = new_max_batch_size
            batch_queue.batch_wait_timeout_s = new_batch_wait_timeout_s
            batch_queue.batch_request_timeout_s = new_request_timeout_s

            future = get_or_create_event_loop().create_future()
            batch_queue.put(_SingleRequest(request_data, future))
            logging.info(
                f"vvv-done [enqueue_request()], request: {request_data.request_id}, interval: {round(interval, 4)}"
            )
            return future

        async def batch_handler_generator(
            first_future: asyncio.Future,
        ) -> AsyncGenerator:
            """Generator that handles generator batch functions."""

            future = first_future
            # start_time = time.time()
            while True:
                try:
                    # print(f"yyy-batch_handler_generator(), future: {future}")
                    start_time = time.time()
                    async_response: _GeneratorResult = await future
                    # time_cost = time.time() - start_time
                    # print(
                    #     f"yyy-batch_handler_generator(), done future: {future}, time_cost: {round(time_cost, 4)}"
                    # )
                    future = async_response.next_future
                    yield async_response.result
                    await asyncio.sleep(0.001)
                except (StopAsyncIteration, StopIteration):
                    break
                except SystemOverloadException as exc:
                    yield json.dumps(
                        ErrorResponse(
                            code=ErrorCode.ENGINE_OVERLOADED, message=exc.detail
                        ).dict()
                    ) + "\n"
                    break

            logging.info("yyy - batch_handler_generator() done")

        # +++++ end defination

        first_future = await enqueue_request(
            request_data=request,
            batch_queue=self.lazy_batch_queue_wrapper.queue,
            new_max_batch_size=self.lazy_batch_queue_wrapper.max_batch_size,
            new_batch_wait_timeout_s=self.lazy_batch_queue_wrapper.batch_wait_timeout_s,
            new_request_timeout_s=self.lazy_batch_queue_wrapper.batch_request_timeout_s,
        )
        # print(
        #     f"ccc2 - [generator_batch_wrapper()], request: {request}, first_future: {first_future}"
        # )
        try:
            generator = batch_handler_generator(first_future)
            # print(
            #     f"ccc3 - [generator_batch_wrapper()], request: {request}, generator: {generator}"
            # )
            # start_time = time.time()
            async for result in generator:
                # time_cost = time.time() - start_time
                # print(
                #     f"ccc4 - [generator_batch_wrapper()], result: {result}, time_cost: {round(time_cost, 4)}"
                # )
                yield result
                # await asyncio.sleep(0.001)
            # generator_batch_wrapper() - end
        except Exception as exc:
            logging.error(
                f"generate_stream_batching_manual exception: {str(exc)}, request_id: {request.request_id}",
                exc_info=exc,
            )


####################################
import uuid

worker_id = str(uuid.uuid4())[:8]

fastapi_app = FastAPI()


default_exception_handler(fastapi_app)

# add request_context_log middleware
fastapi_app.add_middleware(RequestIdContextMiddleware)


@serve.deployment(
    name="TritonInferIngress",
    ray_actor_options={"num_cpus": 1},
)
@serve.ingress(fastapi_app)
class TritonInferIngress:
    def __init__(
        self,
        max_infer_instance: int,
        triton_address: str,
        model_name: str,
        model_path: str,
        redis_host: str,
        redis_port: int,
        redis_db: int,
        redis_key_concurrency_infer_count: str,
        infer_batcher: TritonInferBatcher,
    ) -> None:
        logging.basicConfig(**logging_config)

        self.loop = asyncio.get_running_loop()

        self.max_infer_instance = max_infer_instance
        self.triton_address = triton_address
        self.model_name = model_name
        self.model_path = model_path
        self.redis_host = redis_host
        self.redis_port = redis_port
        self.redis_db = redis_db
        self.redis_key_concurrency_infer_count = redis_key_concurrency_infer_count
        self.from_pretrained_kwargs = None

        logging.info(
            f"TritonInferIngress Start: max_infer_instance: {self.max_infer_instance}, "
            f"triton_address: {self.triton_address}, model_name: {self.model_name}, model_path: {self.model_path}, "
            f"redis_host: {self.redis_host}, redis_port: {self.redis_port}, redis_db: {self.redis_db}, redis_key_concurrency_infer_count: {self.redis_key_concurrency_infer_count}, "
            f"from_pretrained_kwargs: {self.from_pretrained_kwargs}"
        )
        self.infer_batcher: DeploymentHandle = infer_batcher.options(
            # Must set `stream=True` on the handle, then the output will be a
            # response generator.
            stream=True,
            use_new_handle_api=True,
        )

        tokenizer = AutoTokenizer.from_pretrained(self.model_path, use_fast=False)
        tokenizer.pad_token = tokenizer.eos_token
        tokenizer.pad_token_id = tokenizer.eos_token_id
        self.tokenizer = tokenizer

        # worker_address = f"http://{config['host']}:{config['port']}"
        worker_address = None
        self._model_worker = TritonModelWorker(
            controller_addr=None,
            worker_addr=worker_address,
            worker_id=worker_id,
            no_register=True,
            model_path=self.model_path,
            model_names=[self.model_name],
            limit_worker_concurrency=self.max_infer_instance,
            triton_address=self.triton_address,
            tokenizer=tokenizer,
        )
        self._metrics_infer_ingress_request_failure = Counter(
            "triton_infer_ingress_request_failure",
            tag_keys=(
                "path",
                "reason",
            ),
        )
        self._metrics_infer_ingress_request_duration = Gauge(
            "triton_infer_ingress_request_duration", tag_keys=("path",)
        )
        self._metrics_triton_infer_ingress_concurrency_infer = Gauge(
            "triton_infer_ingress_concurrency_infer",
        )
        # End __init__()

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
        # TODO fix in infer worker
        # stop_token_ids.append(self.tokenizer.eos_token_id)
        stop_str = params.get("stop", None)
        top_p = max(top_p, 1e-5)
        if temperature <= 1e-5:
            top_p = 1.0

        normalized_params = {
            "model": model_name,
            "prompt": prompt,
            "len_prompt": len_prompt,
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

        # logging.info(
        #     f"[normalize_genearte_params] normalized: {normalized_params}, original: {params}"
        # )

        return normalized_params

    @fastapi_app.post("/worker_get_embeddings")
    async def api_get_embeddings(self, request: Request):
        try:
            params = await request.json()
            # await acquire_worker_semaphore()
            # release_worker_semaphore()
            return JSONResponse(content=self._model_worker.get_embeddings(params))
        except asyncio.CancelledError:
            logging.warning(f"api_get_embeddings request was cancelled")

    @fastapi_app.post("/worker_get_status")
    async def api_get_status(self, request: Request):
        try:
            return await self._model_worker.get_status()
        except asyncio.CancelledError:
            logging.warning(f"api_get_status request was cancelled")

    @fastapi_app.post("/count_token")
    async def api_count_token(self, request: Request):
        try:
            params = await request.json()
            return await self._model_worker.count_token(params)
        except asyncio.CancelledError:
            logging.warning(f"api_count_token request was cancelled")

    @fastapi_app.post("/worker_get_conv_template")
    async def api_get_conv(self, request: Request):
        try:
            params = await request.json()
            model_path = params["model"]
            return await self._model_worker.get_conv_template(model_path)
        except asyncio.CancelledError:
            logging.warning(f"api_get_conv request was cancelled")

    @fastapi_app.post("/model_details")
    async def api_model_details(self, request: Request):
        try:
            return {"context_length": await self._model_worker.get_context_len()}
        except asyncio.CancelledError:
            logging.warning(f"api_model_details request was cancelled")

    @fastapi_app.get("/ready")
    async def ready(self):
        return "succ"

    @fastapi_app.post("/worker_generate_stream")
    async def api_generate_stream(
        self, request: Request, background_tasks: BackgroundTasks
    ):
        def _release_worker_semaphore(start_ts, path, request_id):
            request_duration = round(time.time() - start_ts, 4)
            self._metrics_infer_ingress_request_duration.set(
                request_duration, tags={"path": path}
            )
            logging.info(
                f"api_generate_stream - done, duration: {request_duration}, request_id: {request_id}"
            )

        try:
            request_id = get_request_id()
            assert request_id != None and len(request_id) > 0

            start_ts = time.time()
            background_tasks.add_task(
                _release_worker_semaphore, start_ts, request.url.path, request_id
            )

            concurrency_infer_count = None
            try:
                redis_client = redis.Redis(
                    host=self.redis_host, port=self.redis_port, db=self.redis_db
                )
                concurrency_infer_count = await redis_client.zcount(
                    name=self.redis_key_concurrency_infer_count,
                    min=int(time.time() - WORKER_API_TIMEOUT),
                    max=NumericFilter.INF,
                )
            except Exception as exc:
                # redis failure don't block inference
                logging.error(
                    f"api_generate_stream - redis get exception, request_id: {request_id}, error: {str(exc)}",
                    exc_info=exc,
                )
            finally:
                await redis_client.aclose()

            if concurrency_infer_count is not None:
                concurrency_infer_count = int(concurrency_infer_count)
                self._metrics_triton_infer_ingress_concurrency_infer.set(
                    concurrency_infer_count
                )
                if concurrency_infer_count >= self.max_infer_instance:
                    self._metrics_infer_ingress_request_failure.inc(
                        tags={"path": request.url.path, "reason": "overload"}
                    )
                    logging.warning(
                        f"api_generate_stream - 429, engine overloaded, now: {concurrency_infer_count}, max: {self.max_infer_instance}, request_id: {request_id}"
                    )
                    return JSONResponse(
                        content={
                            "error_code": ErrorCode.ENGINE_OVERLOADED,
                            "text": f"engine overloaded, id: {request_id}",
                        },
                        status_code=429,
                    )

            start_ts = time.time()
            request_json = await request.json()
            params = self.normalize_genearte_params(request_json)
            assert params != None and len(params) > 0

            request_data = RequestData(
                request_id=request_id,
                request_time=time.time(),
                params=params,
            )
            logging.info(
                f"[api_generate_stream:begin] request_data: {request_data}, uber_trace_id: {get_uber_trace_id()}"
            )
            generator = self.generate_stream_batch(request_data, request.url.path)
            headers = {
                "X-Accel-Buffering": "no",
                "Cache-Control": "no-cache",
            }
            return StreamingResponse(
                generator,
                media_type="application/x-ndjson",
                headers=headers,
                background=background_tasks,
            )
        except asyncio.CancelledError:
            logging.warning(
                f"api_generate_stream request was cancelled, request_data: {request_data}, uber_trace_id: {get_uber_trace_id()}"
            )

    async def generate_stream_batch(
        self, request_data: RequestData, request_path
    ) -> AsyncGenerator[Union[str, StopIteration, StopAsyncIteration], None]:
        start_ts = time.time()
        try:
            # Response generator can be used in an `async for` block.
            generator = self.infer_batcher.generate_stream_batching_manual.remote(
                request_data
            )

            async for data in generator:
                yield data
                await asyncio.sleep(0.001)
        except asyncio.CancelledError:
            self._metrics_infer_ingress_request_failure.inc(
                tags={"path": request_path, "reason": "cancel"}
            )
            logging.warning(
                f"generate_stream_batch request was cancelled, request_id: {request_data.request_id}, time_cost: {round(time.time() - start_ts, 4)}"
            )
        except Exception as exc:
            self._metrics_infer_ingress_request_failure.inc(
                tags={"path": request_path, "reason": "exception"}
            )
            exception_info = str(exc).replace("\n", "\\n")
            stack_info = traceback.format_exc().replace("\n", "\\n")
            logging.error(
                f"generate_stream_batch exception, exception: {exception_info}, request_id: {request_data.request_id}, stack: {stack_info}"
            )

            # TODO replace with
            # yield json.dumps(
            #     {
            #         "error_code": ErrorCode.INTERNAL_ERROR,
            #         "text": f"system error, id: {request_data.request_id}",
            #     }
            # ).encode() + b"\0"


config_path = "/home/homework/conf/triton_worker.yaml"
with open(config_path, "r") as file:
    config = yaml.safe_load(file)
use_mock_infer_worker = config.get("use_mock_infer_worker", False)

print(f"config_path: {config_path}, config: {config}")

default_history_metrics_boundaries = [50, 80, 95, 99]
max_batch_size = config["max_batch_size"]
# NOTE: max_infer_instance = triton_nodes x instance_per_node
max_infer_instance = config["max_infer_instance"]
batch_wait_timeout_s = config["batch_wait_timeout_s"]
batch_request_timeout_s = config["batch_request_timeout_s"]
num_replicas_infer_ingress = config.get("num_replicas_infer_ingress", 3)
num_replicas_infer_batcher = config.get("num_replicas_infer_batcher", 1)
num_replicas_infer_worker = config.get("num_replicas_infer_worker", 6)
max_infer_request = max_batch_size * max_infer_instance

triton_address = config.get("triton_address")
model_name = config.get("model_name", "fastertransformer")
model_path = config.get("model_path", "/home/homework/models")
redis_host = config["redis_host"]
redis_port = config["redis_port"]
redis_db = config["redis_db"]
redis_key_concurrency_infer_count = config["redis_key_concurrency_infer_count"]
redis_key_concurrency_infer_count_expire = config.get(
    "redis_key_concurrency_infer_count_expire", 300
)

if use_mock_infer_worker:
    infer_worker = TritonInferWorkerMock.options(
        max_concurrent_queries=max_infer_instance,
        num_replicas=num_replicas_infer_worker,
    ).bind(
        max_infer_instance=max_infer_instance,
        # triton_address=triton_address,
        # model_name=model_name,
        # model_path=model_path,
        redis_host=redis_host,
        redis_port=redis_port,
        redis_db=redis_db,
        redis_key_concurrency_infer_count=redis_key_concurrency_infer_count,
        redis_key_concurrency_infer_count_expire=redis_key_concurrency_infer_count_expire,
    )
else:
    infer_worker = TritonInferWorker.options(
        max_concurrent_queries=max_infer_instance,
        num_replicas=num_replicas_infer_worker,
    ).bind(
        max_infer_instance=max_infer_instance,
        triton_address=triton_address,
        model_name=model_name,
        model_path=model_path,
        redis_host=redis_host,
        redis_port=redis_port,
        redis_db=redis_db,
        redis_key_concurrency_infer_count=redis_key_concurrency_infer_count,
        redis_key_concurrency_infer_count_expire=redis_key_concurrency_infer_count_expire,
    )

infer_batcher = TritonInferBatcher.options(
    max_concurrent_queries=2000,
    num_replicas=num_replicas_infer_batcher,
).bind(
    max_infer_instance=max_infer_instance,
    max_batch_size=max_batch_size,
    batch_wait_timeout_s=batch_wait_timeout_s,
    batch_request_timeout_s=batch_request_timeout_s,
    infer_worker=infer_worker,
)

app = TritonInferIngress.options(
    max_concurrent_queries=2000,
    num_replicas=num_replicas_infer_ingress,
).bind(
    max_infer_instance=max_infer_instance,
    triton_address=triton_address,
    model_name=model_name,
    model_path=model_path,
    redis_host=redis_host,
    redis_port=redis_port,
    redis_db=redis_db,
    redis_key_concurrency_infer_count=redis_key_concurrency_infer_count,
    infer_batcher=infer_batcher,
)


# ray start
# export RAY_DEDUP_LOGS=0 && export RAY_ENABLE_RECORD_ACTOR_TASK_LOGGING=1 && export RAY_SERVE_ENABLE_EXPERIMENTAL_STREAMING=1 && export RAY_memory_usage_threshold=0.8 && export RAY_SERVE_REQUEST_PROCESSING_TIMEOUT_S=90 && RAY_SERVE_HTTP_KEEP_ALIVE_TIMEOUT_S=0 && export RAY_SERVE_ENABLE_NEW_HANDLE_API=1 && ray stop -f && rm -rvf /tmp/ray/* && ray start --head --disable-usage-stats --dashboard-host 0.0.0.0 --dashboard-port 8265 --metrics-export-port 8275

# serve run -h 0.0.0.0 -p 8080 fastchat.serve.triton_worker_ray_serve:app
# seq 10 | xargs -i{} -P4 bash -c "curl -X GET http://localhost:8000/"

# export RAY_ENABLE_RECORD_ACTOR_TASK_LOGGING=1 && export RAY_SERVE_ENABLE_EXPERIMENTAL_STREAMING=1 && serve run -h 0.0.0.0 -p 8080 fastchat.serve.triton_worker_ray_serve:app
# export RAY_DEDUP_LOGS=0 && export RAY_ENABLE_RECORD_ACTOR_TASK_LOGGING=1 && export RAY_SERVE_ENABLE_EXPERIMENTAL_STREAMING=1 && ray stop -f && ray start --head --disable-usage-stats && serve run -h 0.0.0.0 -p 8080 fastchat.serve.triton_worker_ray_serve:app
# export RAY_DEDUP_LOGS=0 && export RAY_ENABLE_RECORD_ACTOR_TASK_LOGGING=1 && export RAY_SERVE_ENABLE_EXPERIMENTAL_STREAMING=1 && serve run -h 0.0.0.0 -p 8080 fastchat.serve.triton_worker_ray_serve:app

# QPS: 4, inference time: 4s, batch_interval: 1.8s
# batch_size: 4
# seq 10000 | xargs -P 8 -i{} bash -c 'echo test {}; bash /home/homework/curl_worker.sh'
# seq 10000 | xargs -P 8 -i{} bash -c 'echo test {}; bash /home/homework/curl_worker_2s.sh'
# seq 10000 | xargs -P 8 -i{} bash -c 'echo test {}; bash /home/homework/curl_worker_5s.sh'
# seq 10000 | xargs -P 8 -i{} bash -c 'echo test {}; bash /home/homework/curl_worker_10.sh'
# seq 10000 | xargs -P 8 -i{} bash -c 'echo test {}; bash /home/homework/curl_worker_20s.sh'
# seq 2 | xargs -P 2 -i{} bash -c 'echo test {}; bash /home/homework/curl_worker.sh'

# seq 10000 | xargs -P 4 -i{} bash -c 'echo test {}; curl -v "http://10.106.240.11:8108/worker_generate_stream?prompt=www_{}"'
# seq 10000 | xargs -P 4 -i{} bash -c 'echo test {}; curl -v "http://10.106.240.11:8108/worker_generate_stream?prompt=xxx_{}"'
# seq 10000 | xargs -P 4 -i{} bash -c 'echo test {}; curl -v "http://10.106.240.11:8108/worker_generate_stream?prompt=yyy_{}"'
# seq 10000 | xargs -P 4 -i{} bash -c 'echo test {}; curl -v "http://10.106.240.11:8108/worker_generate_stream?prompt=zzz_{}"'


# QPS: 32, inference time: 4s, batch_interval: 1.8s
# batch_size: 32
# seq 10000 | xargs -P 32 -i{} bash -c 'echo test {}; curl -v "http://10.106.240.11:8108/worker_generate_stream?prompt=www_{}"'
# seq 10000 | xargs -P 32 -i{} bash -c 'echo test {}; curl -v "http://10.106.240.11:8108/worker_generate_stream?prompt=xxx_{}"'
# seq 10000 | xargs -P 32 -i{} bash -c 'echo test {}; curl -v "http://10.106.240.11:8108/worker_generate_stream?prompt=yyy_{}"'
# seq 10000 | xargs -P 32 -i{} bash -c 'echo test {}; curl -v "http://10.106.240.11:8108/worker_generate_stream?prompt=zzz_{}"'
