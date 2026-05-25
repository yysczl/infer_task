import asyncio
import copy
import numpy as np
import json
import logging
import time
import traceback
from functools import partial
from tritonclient.grpc import InferenceServerClient, InferInput, InferResult
from tritonclient.utils import InferenceServerException, np_to_triton_dtype
from transformers import AutoTokenizer, LlamaTokenizer, AutoConfig
from fastchat.utils import get_context_length
from typing import Any, List, Dict, Iterable, Optional
from pydantic import BaseModel, Field
from fastchat.serve.model_worker import (
    BaseModelWorker,
    worker_id,
)


def prepare_tensor(name, input):
    t = InferInput(name, input.shape, np_to_triton_dtype(input.dtype))
    t.set_data_from_numpy(input)
    return t


def partial_stop(output, stop_str):
    for i in range(0, min(len(output), len(stop_str))):
        if stop_str.startswith(output[-i:]):
            return True
    return False

class TritonModelWorker(BaseModelWorker):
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
        conv_template: str = None,
        tokenizer: AutoTokenizer = None,
    ):
        # only have 1
        if type(model_names) == str:
            model_names = model_names.split(",")
            print(f"Initialize model names from string to list, after: {model_names}")

        super().__init__(
            controller_addr,
            worker_addr,
            worker_id,
            model_path,
            model_names,
            limit_worker_concurrency,
            conv_template=conv_template,
        )
        ####### base end

        self.triton_address = triton_address
        # tokenizer = AutoTokenizer.from_pretrained(model_path, use_fast=False)
        # tokenizer.pad_token = tokenizer.eos_token
        # # tokenizer.pad_token_id = tokenizer.eos_token_id
        self.tokenizer = tokenizer

        model_config = AutoConfig.from_pretrained(model_path)
        context_len = get_context_length(model_config)
        self.context_len = context_len

        if not no_register:
            self.init_heart_beat()

        logging.info(
            f"[Triton worker] Loading the models [{self.model_names}] on worker {worker_id}, upstream: {self.triton_address}"
        )

    async def get_embeddings(self, params):
        raise RuntimeError("Not Implement Yet")

    async def get_status(self):
        return super().get_status()

    async def get_context_len(self):
        return self.context_len

    async def count_token(self, params):
        return super().count_token(params=params)

    async def get_conv_template(self, model_path: str):
        return super().get_conv_template(model_path=model_path)


class RequestData(BaseModel):
    request_id: str = None
    request_time: float = time.time()
    # enqueue_cost: float = 0
    queue_cost: float = 0
    initial_cost: float = 0
    infer_cost: float = 0
    full_cost: float = 0
    params: Dict[str, Any] = None


class LlamaTritonRequest:
    def __init__(
        self,
        request_id,
        prompt,
        request_output_len,  # max_new_tokens
        temperature,
        repetition_penalty,
        presence_penalty: Optional[float] = 0.0,
        len_penalty: Optional[float] = 0.0,
        beam_width: Optional[int] = 1,
        beam_search_diversity_rate: Optional[float] = 0.0,
        top_p: Optional[float] = 1.0,
        top_k: Optional[int] = 0,
        model_name: Optional[str] = None,
        is_return_log_probs: Optional[bool] = False,
        random_seed: Optional[int] = 0,
        # additional arguments
        end_id: Optional[int] = None,
        start_id: Optional[int] = None,
        echo: Optional[bool] = False,
        stop_token_ids: Optional[List[int]] = [],
        stop: Optional[str] = None,
    ):
        top_p = max(top_p, 1e-5)
        if temperature <= 1e-5:
            top_p = 1.0

        self.request_id = request_id
        self.prompt = prompt
        self.input_ids = []
        self.input_length = 0
        self.beam_width = beam_width
        self.max_new_tokens = request_output_len
        self.runtime_top_k = top_k
        self.runtime_top_p = top_p
        self.len_penalty = len_penalty
        self.random_seed = random_seed
        self.beam_search_diversity_rate = beam_search_diversity_rate
        self.temperature = temperature
        self.presence_penalty = presence_penalty
        self.repetition_penalty = repetition_penalty
        self.start_id = start_id
        self.end_id = end_id
        self.is_return_log_probs = is_return_log_probs
        # additional properties
        self.model_name = model_name
        self.stop_token_ids = stop_token_ids
        self.stop = stop
        self.echo = echo


from fastchat.protocol.openai_api_protocal_extend import UsageInfoExtend


class LlamaTritonResponse(BaseModel):
    request_id: str
    triton_request_id: str
    request_time: float
    output_tokens: str = None
    output_ids: List[int] = None
    sequence_length: int = None
    cum_log_probs: float = None
    output_log_probs: List[float] = None
    usage_info: UsageInfoExtend = UsageInfoExtend()
    stopped: bool = False
    partially_stopped: bool = False
    finish_reason: str = None
    batched_time: float = 0.0
    infer_initial_time: float = 0.0
    infer_stopped_time: float = 0.0


class LlamaTritonRequestBuilder:
    def __init__(self, tokenizer: AutoTokenizer, context_len=2048):
        self.tokenizer = tokenizer
        self.context_len = context_len
        self.requests: List[LlamaTritonRequest] = []
        self.max_output_len = None
        self.max_input_len = None
        self.is_return_log_prob = False

    def add_request(self, request: LlamaTritonRequest):
        logging.info(f"add request: {request.__dict__}")

        if len(request.prompt) <= 0:
            raise ValueError("prompt cannot empty")

        if request.max_new_tokens <= 0:
            raise ValueError("max_new_tokens must greater than 0")

        if request.start_id is None:
            request.start_id = self.tokenizer.bos_token_id

        if request.end_id is None:
            request.end_id = self.tokenizer.eos_token_id

        request.stop_token_ids.append(self.tokenizer.eos_token_id)

        inputs = self.tokenizer(
            request.prompt,
            padding=True,
            return_length=True,
            return_attention_mask=False,
        )
        request.input_ids = inputs["input_ids"]
        request.input_length = inputs["length"]

        self.requests.append(request)

    def to_triton_inputs(self):
        prompts = []
        input_ids = []
        input_ids_lengths = []
        max_new_tokens = []
        runtime_top_k = []
        runtime_top_p = []
        beam_search_diversity_rate = []
        temperature = []
        len_penalty = []
        repetition_penalty = []
        random_seed = []
        is_return_log_probs = []
        beam_width = []
        start_id = []
        end_id = []

        is_return_log_prob = False
        for request in self.requests:
            prompts.append(request.prompt)
            max_new_tokens.append([request.max_new_tokens])
            runtime_top_k.append([request.runtime_top_k])
            runtime_top_p.append([request.runtime_top_p])
            beam_search_diversity_rate.append([request.beam_search_diversity_rate])
            temperature.append([request.temperature])
            len_penalty.append([request.len_penalty])
            repetition_penalty.append([request.repetition_penalty])
            random_seed.append([request.random_seed])
            beam_width.append([request.beam_width])
            start_id.append([request.start_id])
            end_id.append([request.end_id])
            # is_return_log_probs.append([request.is_return_log_probs])
            if request.is_return_log_probs:
                is_return_log_prob = True

        batch_size = len(prompts)

        # 根据 prompt计算 input_ids
        inputs_ = self.tokenizer(
            prompts,
            padding=True,
            return_length=True,
            return_attention_mask=False,
        )
        input_ids = inputs_["input_ids"]
        for input_length in inputs_["length"]:
            input_ids_lengths.append([input_length])

        # TODO truncate input_ids
        # max_input_len = self.context_len - max_new_tokens - 1
        # if max_input_len > len(input_ids):
        #     logger.warning(
        #         f"truncate input_ids, from {len(input_ids)} to {max_input_len}"
        #     )
        # input_ids = input_ids[-max_input_len:]

        input_ids_ = np.array(input_ids, dtype=np.uint32)
        max_input_len = input_ids_.shape[1]
        assert batch_size == input_ids_.shape[0]

        input_lengths_ = (max_input_len * np.ones([batch_size, 1])).astype(np.uint32)
        input_lengths_raw_ = np.array(input_ids_lengths, dtype=np.uint32)
        max_new_tokens_ = np.array(max_new_tokens, dtype=np.uint32)
        runtime_top_k_ = np.array(runtime_top_k, dtype=np.uint32)
        runtime_top_p_ = np.array(runtime_top_p, dtype=np.float32)
        beam_search_diversity_rate_ = np.array(
            beam_search_diversity_rate, dtype=np.float32
        )
        temperature_ = np.array(temperature, dtype=np.float32)
        len_penalty_ = np.array(len_penalty, dtype=np.float32)
        repetition_penalty_ = np.array(repetition_penalty, dtype=np.float32)
        random_seed_ = np.array(random_seed, dtype=np.uint64)
        is_return_log_probs_ = is_return_log_prob * np.ones([batch_size, 1], dtype=bool)
        beam_width_ = np.array(beam_width, dtype=np.uint32)
        start_id_ = np.array(start_id, dtype=np.uint32)
        end_id_ = np.array(end_id, dtype=np.uint32)

        self.max_input_len = input_lengths_raw_.max()
        self.max_output_len = max_new_tokens_.max()
        self.is_return_log_prob = is_return_log_prob

        logging.info(
            f"to_triton_inputs: input_ids_.shape: {input_ids_.shape}, {input_ids_.shape[0]}, "
            f"input_lengths_: {input_lengths_}, input_lengths_raw_: {input_lengths_raw_}, "
            f"max_new_tokens: {self.max_output_len}, max_new_tokens_: {max_new_tokens_}, "
            f"input_ids_: {input_ids_}"
        )

        inputs_ = [
            prepare_tensor("input_ids", input_ids_),
            prepare_tensor("input_lengths", input_lengths_raw_),
            prepare_tensor("request_output_len", max_new_tokens_),
            prepare_tensor("runtime_top_k", runtime_top_k_),
            prepare_tensor("runtime_top_p", runtime_top_p_),
            prepare_tensor("beam_search_diversity_rate", beam_search_diversity_rate_),
            prepare_tensor("temperature", temperature_),
            prepare_tensor("len_penalty", len_penalty_),
            prepare_tensor("repetition_penalty", repetition_penalty_),
            prepare_tensor("random_seed", random_seed_),
            prepare_tensor("is_return_log_probs", is_return_log_probs_),
            prepare_tensor("beam_width", beam_width_),
            prepare_tensor("start_id", start_id_),
            prepare_tensor("end_id", end_id_),
        ]
        logging.debug(f"inputs_: {inputs_}")
        return inputs_


class LlamaTritonResponseHandler:
    def __call__(self, response: LlamaTritonResponse, exc: Exception = None) -> Any:
        if exc is not None:
            stack_str = traceback.format_exc()
            logging.error(
                f"[LlamaTritonResponseHandler] exception: {str(exc)}, stack: {stack_str}"
            )
        else:
            logging.info(f"[LlamaTritonResponseHandler] response: {response.dict()}\n")


class LlamaTritonInfer:
    def __init__(self, triton_address: str, tokenizer: AutoTokenizer) -> None:
        # triton_address = "localhost:8101"
        # model_path = "/home/homework/models"
        # if tokenizer is None:
        #     tokenizer = LlamaTokenizer.from_pretrained(model_path)
        #     if tokenizer.pad_token == None:
        #         tokenizer.pad_token = tokenizer.eos_token
        #         tokenizer.pad_token_id = tokenizer.eos_token_id

        # self.model_path: str = model_path
        self.triton_address: str = triton_address
        self.tokenizer: AutoTokenizer = tokenizer

    # # TODO fix params
    # async def process_params(self, params):
    #     context = params.pop("prompt")
    #     request_id = params.pop("request_id")
    #     temperature = float(params.get("temperature", 1.0))
    #     top_p = float(params.get("top_p", 1.0))
    #     max_new_tokens = params.get("max_new_tokens", 256)
    #     stop_str = params.get("stop", None)
    #     stop_token_ids = params.get("stop_token_ids", None) or []
    #     stop_token_ids.append(self.tokenizer.eos_token_id)
    #     echo = params.get("echo", True)

    #     # Handle stop_str
    #     if isinstance(stop_str, str) and stop_str != "":
    #         stop = [stop_str]
    #     elif isinstance(stop_str, list) and stop_str != []:
    #         stop = stop_str
    #     else:
    #         stop = []

    #     for tid in stop_token_ids:
    #         stop.append(self.tokenizer.decode(tid))

    def process_llama_triton_response(
        self,
        idx,
        tokenizer: AutoTokenizer,
        request: LlamaTritonRequest,
        response: LlamaTritonResponse,
        output_ids: List[int],
        output_ids_len: int,
        cum_log_probs: float = None,
        log_probs: List[float] = None,
    ):
        request_id = request.request_id
        prompt = request.prompt
        prompt_len = len(prompt)
        request_output_len = request.max_new_tokens
        input_ids = request.input_ids
        input_ids_len = request.input_length
        echo = request.echo
        stop_token_ids = request.stop_token_ids
        stop_str = request.stop

        # find real_output_ids_len by stop_token_ids
        real_output_ids_len = 0
        for output_id in output_ids:
            if output_id in stop_token_ids and real_output_ids_len > input_ids_len:
                # print(f"real_output_ids_len: {real_output_ids_len}, output_id: {output_id}, stop_token_ids: {stop_token_ids}")
                # stopped = True
                break
            real_output_ids_len += 1

        completion_tokens = real_output_ids_len - input_ids_len

        if response.sequence_length == real_output_ids_len:
            response.stopped = True
            logging.debug(
                f"request: {request_id}, skip as no new output token found, now: {response.sequence_length}, new: {real_output_ids_len}"
            )
            return response

        logging.info(
            f"request: {request_id}, echo: {echo}, input_ids_len: {input_ids_len}, real_output_ids_len: {real_output_ids_len}, output_ids_len: {output_ids_len}"
        )

        if echo:
            output_ids_new = output_ids[:real_output_ids_len]
            rfind_start = prompt_len
            if request.is_return_log_probs:
                log_probs_new = log_probs[:real_output_ids_len]
        else:
            output_ids_new = output_ids[input_ids_len:real_output_ids_len]
            rfind_start = 0
            if request.is_return_log_probs:
                log_probs_new = log_probs[input_ids_len:real_output_ids_len]

        # logging.debug(f"echo: {echo}, output_ids_new: {output_ids_new}, output_ids: {output_ids}")

        output_tokens = self.tokenizer.decode(
            np.array(output_ids_new),
            skip_special_tokens=True,
            spaces_between_special_tokens=False,
        )

        print(
            f"request: {request_id}, output_tokens:"
            + output_tokens.replace("\n", "\\n")
        )

        stopped = False
        partially_stopped = False
        if stop_str:
            if isinstance(stop_str, str):
                pos = output_tokens.rfind(stop_str, rfind_start)
                if pos != -1:
                    output_tokens = output_tokens[:pos]
                    stopped = True
                else:
                    partially_stopped = partial_stop(output_tokens, stop_str)
            elif isinstance(stop_str, Iterable):
                for each_stop in stop_str:
                    pos = output_tokens.rfind(each_stop, rfind_start)
                    if pos != -1:
                        # print(f"each_stop:{json.dumps(each_stop)}, output:{output}")
                        output_tokens = output_tokens[:pos]
                        stopped = True
                        break
                    else:
                        partially_stopped = partial_stop(output_tokens, each_stop)
                        if partially_stopped:
                            break
            else:
                raise ValueError("Invalid stop field type.")

        time_cost = time.time() - request.request_begin_time

        if idx == 0:
            response.usage_info.inital_cost = round(time_cost, 4)
        response.usage_info.total_cost = round(time_cost, 4)

        # Prevent yielding partial stop sequence
        response.partially_stopped = partially_stopped

        response.output_tokens = output_tokens
        response.output_ids = output_ids_new
        response.sequence_length = real_output_ids_len
        if request.is_return_log_probs:
            response.cum_log_probs = cum_log_probs
            response.output_log_probs = log_probs_new

        # update usage_info
        usage_info = response.usage_info
        usage_info.prompt_tokens = input_ids_len
        usage_info.completion_tokens = completion_tokens
        usage_info.total_tokens = real_output_ids_len
        usage_info.prompt_throughout = round(input_ids_len / time_cost, 4)
        usage_info.completion_throughout = round(completion_tokens / time_cost, 4)
        usage_info.total_throughout = round(real_output_ids_len / time_cost, 4)
        response.usage_info = usage_info

        if stopped:
            print(f"stopped: {stopped}")
            response.stopped = stopped

        logging.debug(
            f"request: {request_id}, process_llama_triton_response, input_ids_len: {input_ids_len}, output_ids_len: {output_ids_len}, cum_log_probs: {response.cum_log_probs}, usage: {response.usage_info}"
        )

        return response

    async def infer(
        self,
        triton_request_id: str,
        requests: List[LlamaTritonRequest],
        response_handler: LlamaTritonResponseHandler,
    ):
        triton_address = self.triton_address
        logging.info(
            f"[LlamaTritonInfer:infer]: {len(requests)} requests, triton_request_id: {triton_request_id}, target: {triton_address}"
        )

        request_builder = LlamaTritonRequestBuilder(tokenizer=self.tokenizer)
        for request in requests:
            request_builder.add_request(request=request)

        # 创建 Triton 客户端
        with InferenceServerClient(url=triton_address, verbose=False) as triton_client:
            # TODO update model name in triton worker config
            model_name = "fastertransformer"
            user_data = UserData()

            # send stream infer request
            inputs_ = request_builder.to_triton_inputs()
            max_output_len = request_builder.max_output_len
            max_input_length = request_builder.max_input_len
            is_return_log_prob = request_builder.is_return_log_prob
            batch_size = len(requests)

            triton_client.start_stream(callback=partial(callback, user_data))
            triton_client.async_stream_infer(
                model_name=model_name,
                request_id=triton_request_id,
                inputs=inputs_,
                enable_empty_final_response=True,
            )

            # initialize triton_responses(avoid if condition in for loop)
            triton_responses: List[LlamaTritonResponse] = []
            for batch_idx in range(batch_size):
                triton_responses.append(LlamaTritonResponse())

            # max try times as max_new_tokens
            for idx in range(max_output_len):
                # retrieve infer result from response queue
                data_item = user_data._response_queue.get()

                if type(data_item) == InferenceServerException:
                    # TODO !!! fail all related requests
                    raise data_item

                infer_result: InferResult = data_item
                response = infer_result.get_response()
                if not response.id:
                    # TODO !!! fail all related requests
                    raise ValueError("No response id found. Was a request_id provided?")
                assert triton_request_id == response.id

                stopped = False
                # Detect final response. Parameters are oneof and we expect bool_param
                triton_final_response = response.parameters.get("triton_final_response")
                if triton_final_response != None and triton_final_response.bool_param:
                    logging.info(f"triton_final_response: {triton_final_response}")
                    stopped = True

                # logging.info(f"infer result response: {response}")
                output_ids_ = infer_result.as_numpy("output_ids")
                output_ids_ = output_ids_.squeeze(axis=1)
                output_ids_len_ = infer_result.as_numpy("sequence_length")
                output_ids_len_ = output_ids_len_.squeeze(axis=1)
                if is_return_log_prob:
                    cum_log_probs_ = infer_result.as_numpy("cum_log_probs")
                    cum_log_probs_ = cum_log_probs_.squeeze(axis=1)
                    log_probs_ = infer_result.as_numpy("output_log_probs")
                    log_probs_ = log_probs_.squeeze(axis=1)

                for batch_idx in range(batch_size):
                    triton_request = requests[batch_idx]
                    triton_response = triton_responses[batch_idx]
                    triton_response.request_id = triton_request.request_id
                    triton_response.triton_request_id = triton_request_id

                    if is_return_log_prob:
                        cum_log_probs_batch = cum_log_probs_[batch_idx]
                        log_probs_batch = log_probs_[batch_idx]
                        logging.debug(
                            f"request: {triton_request.request_id}, infer result - {idx}/{max_output_len}, batch: {batch_idx}, shapes: {output_ids_.shape}, {output_ids_len_.shape}, {cum_log_probs_.shape}, {log_probs_.shape}"
                        )
                    else:
                        cum_log_probs_batch = None
                        log_probs_batch = None
                        logging.debug(
                            f"request: {triton_request.request_id}, infer result - {idx}/{max_output_len}, batch: {batch_idx}, shapes: {output_ids_.shape}, {output_ids_len_.shape}, {cum_log_probs_batch}, {log_probs_batch}"
                        )

                    # print(triton_response)
                    if triton_response.stopped:
                        logging.info(
                            f"request: {triton_request.request_id}, skip as request already stopped"
                        )
                        continue

                    triton_response = self.process_llama_triton_response(
                        idx=idx,
                        tokenizer=self.tokenizer,
                        request=triton_request,
                        response=triton_response,
                        output_ids=output_ids_[batch_idx],
                        output_ids_len=output_ids_len_[batch_idx],
                        cum_log_probs=cum_log_probs_batch,
                        log_probs=log_probs_batch,
                    )

                    # Finish stream event, which contains finish reason
                    if idx == triton_request.max_new_tokens - 1:
                        finish_reason = "length"
                        triton_response.stopped = True
                    elif stopped:
                        finish_reason = "stop"
                        triton_response.stopped = True
                    else:
                        finish_reason = None

                    triton_response.finish_reason = finish_reason

                    triton_responses[batch_idx] = triton_response

                    response_handler(triton_response, None)

                if stopped:
                    break

        await asyncio.sleep(3)


# from asyncio import Queue
from queue import Queue


class UserData:
    def __init__(self):
        self._response_queue: Queue = Queue()


def callback(
    user_data: UserData,
    result: InferResult,
    error: InferenceServerException,
):
    # 结果输出
    if error:
        user_data._response_queue.put(error)
        logging.info(f"error: {error}")
        raise (error)
    else:
        user_data._response_queue.put(result)
        logging.info(f"result: {result}")
