import argparse
import asyncio
import json
import logging
import os
import queue
import time
import traceback
import uuid
from functools import partial
from typing import List

import numpy as np
import tritonclient.grpc as grpcclient
import uvicorn
from aioprometheus import MetricsMiddleware
from aioprometheus.asgi.starlette import metrics
from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastchat.constants import WORKER_API_TIMEOUT
from fastchat.protocol.openai_api_protocal_extend import UsageInfoExtend
from fastchat.serve.model_worker import BaseModelWorker, worker_id
from fastchat.utils import get_context_length
from transformers import AutoConfig, AutoTokenizer, LlamaTokenizer
from tritonclient.utils import InferenceServerException, np_to_triton_dtype

from pylib.fastapi import (RequestIdContextMiddleware,
                           default_exception_handler, get_request_id,
                           get_uber_trace_id)
from pylib.zlog.logger import LOGGING_CONFIG, build_logger

TIMEOUT_KEEP_ALIVE = 5  # seconds

build_logger("infer_worker", "infer_worker_trt")


class UserData:

    def __init__(self):
        self._completed_requests = queue.Queue()


def random_uuid():
    random_uuid = uuid.uuid4()
    return random_uuid.hex


np_bfloat16 = np.dtype("V2", metadata={"dtype": "bfloat16"})

_str_to_np_dict = dict(
    float16=np.float16,
    float32=np.float32,
    int32=np.int32,
    bfloat16=np_bfloat16,
)


def str_dtype_to_np(dtype):
    ret = _str_to_np_dict.get(dtype)
    assert ret is not None, f"Unsupported dtype: {dtype}"
    return ret


def prepare_tensor(name, input):
    t = grpcclient.InferInput(name, input.shape, np_to_triton_dtype(input.dtype))
    t.set_data_from_numpy(input)
    return t


def prepare_outputs(output_names):

    outputs = []
    for output_name in output_names:
        outputs.append(grpcclient.InferRequestedOutput(output_name))
    return outputs


def prepare_inputs(
    random_seed_data,
    input_ids_data,
    input_lengths_data,
    request_output_len_data,
    beam_width_data,
    temperature_data,
    repetition_penalty_data,
    len_penalty_data,
    presence_penalty_data,
    frequency_penalty_data,
    streaming_data,
    end_id,
    pad_id,
    prompt_embedding_table_data,
    prompt_vocab_size_data,
    lora_weights_data,
    lora_config_data,
    return_log_probs_data,
    top_k_data,
    top_p_data,
    draft_ids_data,
    return_context_logits_data,
    return_generation_logits_data,
):
    inputs = [
        prepare_tensor("random_seed", random_seed_data),
        prepare_tensor("input_ids", input_ids_data),
        prepare_tensor("input_lengths", input_lengths_data),
        prepare_tensor("request_output_len", request_output_len_data),
        prepare_tensor("beam_width", beam_width_data),
        prepare_tensor("temperature", temperature_data),
        prepare_tensor("streaming", streaming_data),
        prepare_tensor("end_id", end_id),
        prepare_tensor("pad_id", pad_id),
        prepare_tensor("return_log_probs", return_log_probs_data),
        prepare_tensor("runtime_top_k", top_k_data),
        prepare_tensor("runtime_top_p", top_p_data),
    ]
    if prompt_embedding_table_data is not None:
        inputs += [
            prepare_tensor("prompt_embedding_table", prompt_embedding_table_data),
            prepare_tensor("prompt_vocab_size", prompt_vocab_size_data),
        ]
    if lora_weights_data is not None:
        inputs += [
            prepare_tensor("lora_weights", lora_weights_data),
            prepare_tensor("lora_config", lora_config_data),
        ]
    if len_penalty_data is not None:
        inputs += [
            prepare_tensor("len_penalty", len_penalty_data),
        ]
    if repetition_penalty_data is not None:
        inputs += [
            prepare_tensor("repetition_penalty", repetition_penalty_data),
        ]
    if presence_penalty_data is not None:
        inputs += [
            prepare_tensor("presence_penalty", presence_penalty_data),
        ]
    if frequency_penalty_data is not None:
        inputs += [
            prepare_tensor("frequency_penalty", frequency_penalty_data),
        ]
    if draft_ids_data is not None:
        inputs += [
            prepare_tensor("draft_input_ids", draft_ids_data),
        ]
    if return_context_logits_data is not None:
        inputs += [
            prepare_tensor("return_context_logits", return_context_logits_data),
        ]
    if return_generation_logits_data is not None:
        inputs += [
            prepare_tensor("return_generation_logits", return_generation_logits_data),
        ]
    return inputs


def prepare_stop_signals():

    inputs = [
        grpcclient.InferInput("input_ids", [1, 1], "INT32"),
        grpcclient.InferInput("input_lengths", [1, 1], "INT32"),
        grpcclient.InferInput("request_output_len", [1, 1], "INT32"),
        grpcclient.InferInput("stop", [1, 1], "BOOL"),
    ]

    inputs[0].set_data_from_numpy(np.empty([1, 1], dtype=np.int32))
    inputs[1].set_data_from_numpy(np.zeros([1, 1], dtype=np.int32))
    inputs[2].set_data_from_numpy(np.array([[0]], dtype=np.int32))
    inputs[3].set_data_from_numpy(np.array([[True]], dtype="bool"))

    return inputs


def check_output_names(expected_outputs, infer_result):
    if expected_outputs:
        output_names = set([o.name for o in infer_result._result.outputs])
        if set(expected_outputs) != output_names:
            raise Exception(
                f"expected outputs do not match actual outputs {expected_outputs} != {output_names}"
            )


# Define the callback function. Note the last two parameters should be
# result and error. InferenceServerClient would povide the results of an
# inference as grpcclient.InferResult in result. For successful
# inference, error will be None, otherwise it will be an object of
# tritonclientutils.InferenceServerException holding the error details
def callback(
    user_data,
    result: grpcclient.InferResult,
    error: grpcclient.InferenceServerException,
    streaming=True,
):
    if error:
        user_data._completed_requests.put(error)
    else:
        user_data._completed_requests.put(result)
        # if streaming:
        #     if result.get_output("output_ids") is not None:
        #         output_ids = result.as_numpy("output_ids")
        #         seq_lens = result.as_numpy("sequence_length")
        #         if seq_lens == None or seq_lens[0][0] > 0:
        #             tokens = list(output_ids[0][0])
        #             print(f"tokens: {result.get_response()}", flush=True)


class TrtWorker(BaseModelWorker):
    def __init__(
        self,
        controller_addr: str,
        worker_addr: str,
        worker_id: str,
        model_path: str,
        model_names: List[str],
        limit_worker_concurrency: int,
        no_register: bool,
        conv_template: str,
        multi_token_steps: int,
        triton_address: str,
        lora_path: str,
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
            conv_template,
        )

        self.triton_address = triton_address
        # tokenizer = AutoTokenizer.from_pretrained(model_path, padding_side="left")
        tokenizer = AutoTokenizer.from_pretrained(model_path, use_fast=False)
        if tokenizer.pad_token == None:
            tokenizer.pad_token = self.tokenizer.eos_token
        pad_id = tokenizer.encode(tokenizer.pad_token, add_special_tokens=False)[0]
        end_id = tokenizer.encode(tokenizer.eos_token, add_special_tokens=False)[0]
        self.tokenizer = tokenizer
        self.tokenizer_pad_id = pad_id
        self.tokenizer_end_id = end_id

        model_config = AutoConfig.from_pretrained(model_path)
        print(model_config)

        self.context_len = get_context_length(model_config)
        self.multi_token_steps = multi_token_steps

        self.lora_path = lora_path

        if not no_register:
            self.init_heart_beat()
        logging.info(
            f"[TrtLLM worker] Loading the models [{self.model_names}] on worker {worker_id}, upstream: {self.triton_address}"
        )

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

    async def generate_stream(self, params):
        tokenizer = self.tokenizer
        start_time = time.time()

        triton_model_name = "tensorrt_llm"
        model_name = params.get("model")
        assert model_name is not None and len(model_name) > 0

        request_id = random_uuid()
        streaming = True
        stream_timeout = 60
        prompt = params.pop("prompt")
        top_k = params.get("top_k", 0)  # default value: TRT: 0, vllm: -1
        top_p = float(params.get("top_p", 0.7))
        beam_search_diversity_rate = float(
            params.get("beam_search_diversity_rate", 0.0)
        )
        random_seed = params.get("random_seed", 0)
        temperature = float(params.get("temperature", 0.7))
        # len_penalty, default value: TRT: 1.0, vllm: 1.0
        len_penalty = float(params.get("len_penalty", 1.0))
        # repetition_penalty, default value: TRT: 1.0, vllm: 1.0
        repetition_penalty = float(params.get("repetition_penalty", 1.0))
        # frequency_penalty, default value: TRT: 0.0, vllm: 0.0
        frequency_penalty = float(params.get("frequency_penalty", 0.0))
        # presence_penalty, default value: TRT: 0.0, vllm: 0.0
        presence_penalty = float(params.get("presence_penalty", 0.0))

        # FIXME hardcode frequency_penalty & presence_penalty value for TRT LLM
        frequency_penalty = 0.0
        presence_penalty = 0.0

        return_log_probs = params.get("is_return_log_probs", False)
        return_context_logits = params.get("is_return_context_logits", False)
        return_generation_logits = params.get("is_return_generation_logits", False)
        beam_width = params.get("beam_width", 1)
        # TODO supoort beam_width > 1
        assert beam_width == 1
        max_new_tokens = params.get("max_new_tokens", 512)
        echo = params.get("echo", False)
        stop_token_ids = params.get("stop_token_ids", None) or []
        stop_token_ids.append(tokenizer.eos_token_id)
        top_p = max(top_p, 1e-5)
        if temperature <= 1e-5:
            top_p = 1.0
        batch_sequences = [prompt]
        # TODO New Parameters
        draft_ids = None
        prompt_embedding_table_path = ""
        dtype = "float16"
        prompt_task_id = 0
        requested_outputs = []
        stop_after_ms = 0
        stop_via_request_cancel = False

        params_real = {
            "model": model_name,
            "echo": echo,
            "prompt": prompt,
            "top_k": top_k,
            "top_p": top_p,
            "stop_token_ids": stop_token_ids,
            "max_new_tokens": max_new_tokens,
            "random_seed": random_seed,
            "temperature": temperature,
            "len_penalty": len_penalty,
            "repetition_penalty": repetition_penalty,
            "frequency_penalty": frequency_penalty,
            "presence_penalty": presence_penalty,
        }

        pad_id_data = np.array([[self.tokenizer_pad_id]], dtype=np.int32)
        end_id_data = np.array([[self.tokenizer_end_id]], dtype=np.int32)
        input_ids = [tokenizer.encode(prompt)]

        # Get the prompt embedding table for the task id
        prompt_embedding_table_data = None
        prompt_vocab_size_data = None
        if prompt_embedding_table_path != "":
            prompt_table = np.load(prompt_embedding_table_path)
            prompt_table = prompt_table.astype(str_dtype_to_np(dtype))
            task_vocab_size = prompt_table.shape[1]

            # squeeze the first 2 dimensions
            prompt_embedding_table_data = prompt_table[prompt_task_id]
            prompt_embedding_table_data = np.expand_dims(
                prompt_table[prompt_task_id], axis=0
            )

            prompt_vocab_size = [[task_vocab_size]]
            prompt_vocab_size_data = np.array(prompt_vocab_size, dtype=np.int32)

        # TODO finish lora related logical
        lora_path = self.lora_path
        lora_weights_data = None
        lora_config_data = None
        # if lora_path is not None and lora_path != "":
        if lora_path:
            lora_weights_data = np.load(
                os.path.join(lora_path, "model.lora_weights.npy")
            )
            try:
                lora_config_data = np.load(
                    os.path.join(lora_path, "model.lora_config.npy")
                )
            except Exception:
                lora_config_data = np.load(
                    os.path.join(lora_path, "model.lora_keys.npy")
                )

        random_seed_data = np.array([[random_seed]], dtype=np.uint64)
        input_ids_data = np.array(input_ids, dtype=np.int32)
        input_lengths = [[len(input)] for input in input_ids]
        input_lengths_data = np.array(input_lengths, dtype=np.int32)
        request_output_len = [[max_new_tokens]]
        request_output_len_data = np.array(request_output_len, dtype=np.int32)
        beam_widths = [[beam_width]]
        beam_width_data = np.array(beam_widths, dtype=np.int32)
        top_ks = [[top_k]]
        top_k_data = np.array(top_ks, dtype=np.int32)
        top_ps = [[top_p]]
        top_p_data = np.array(top_ps, dtype=np.float32)
        temperatures = [[temperature]]
        temperature_data = np.array(temperatures, dtype=np.float32)
        return_log_probs = [[return_log_probs]]
        return_log_probs_data = np.array(return_log_probs, dtype=bool)

        return_context_logits_data = None
        if return_context_logits:
            return_context_logits_data = np.array([[return_context_logits]], dtype=bool)

        return_generation_logits_data = None
        if return_generation_logits:
            return_generation_logits_data = np.array(
                [[return_generation_logits]], dtype=bool
            )

        len_penalty_data = None
        if len_penalty is not None:
            len_penalty = [[len_penalty]]
            repetition_penalty_data = np.array(len_penalty, dtype=np.float32)
        repetition_penalty_data = None
        if repetition_penalty is not None:
            repetition_penalty = [[repetition_penalty]]
            repetition_penalty_data = np.array(repetition_penalty, dtype=np.float32)
        presence_penalty_data = None
        if presence_penalty is not None:
            presence_penalty = [[presence_penalty]]
            presence_penalty_data = np.array(presence_penalty, dtype=np.float32)
        frequency_penalty_data = None
        if frequency_penalty is not None:
            frequency_penalty = [[frequency_penalty]]
            frequency_penalty_data = np.array(frequency_penalty, dtype=np.float32)
        streaming = [[streaming]]
        streaming_data = np.array(streaming, dtype=bool)

        draft_ids_data = None
        if draft_ids is not None:
            draft_ids_data = np.array(draft_ids, dtype=np.int32)

        inputs = prepare_inputs(
            random_seed_data,
            input_ids_data,
            input_lengths_data,
            request_output_len_data,
            beam_width_data,
            temperature_data,
            repetition_penalty_data,
            len_penalty_data,
            presence_penalty_data,
            frequency_penalty_data,
            streaming_data,
            end_id_data,
            pad_id_data,
            prompt_embedding_table_data,
            prompt_vocab_size_data,
            lora_weights_data,
            lora_config_data,
            return_log_probs_data,
            top_k_data,
            top_p_data,
            draft_ids_data,
            return_context_logits_data,
            return_generation_logits_data,
        )

        if requested_outputs:
            # Must have at least output_ids in requested outputs
            if "output_ids" not in requested_outputs:
                raise Exception(
                    f'requested outputs must at least have "output_ids", request_id: {request_id}'
                )
            outputs = prepare_outputs(requested_outputs)
        else:
            outputs = None

        stop_inputs = None
        if stop_after_ms > 0 and not stop_via_request_cancel:
            stop_inputs = prepare_stop_signals()


        input_echo_len = input_lengths[0]
        if echo:
            actual_output_ids = input_ids[0]
        else:
            actual_output_ids = []

        # actual_output_ids = input_ids[0] if echo else []
        # print(
        #     f"echo: {echo}, input_ids[0]: {input_ids[0]}, initial actual_output_ids: {actual_output_ids}"
        # )

        sequence_lengths = []
        cum_log_probs = None
        output_log_probs = None
        context_logits = None
        generation_logits = None

        user_data = UserData()
        usage_info = UsageInfoExtend()

        verbose = False
        is_first_token = True
        is_stopped = False
        first_cost = 0
        total_cost = 0
        prompt_tokens = 0
        completion_tokens = 0
        completion_throughput = 0
        model_version = os.getenv("MODEL_ID", "unknown")
        multi_token_steps = self.multi_token_steps
        response_stopped = False

        results_queue = asyncio.Queue()

        def _infer_callback(
            results_queue: asyncio.Queue,
            result: grpcclient.InferResult,
            error: grpcclient.InferenceServerException,
        ):
            if error:
                logging.error(f"Triton infer result error: {error}")
                results_queue.put_nowait(error)
            else:
                results_queue.put_nowait(result)

        with grpcclient.InferenceServerClient(
            url=self.triton_address, verbose=verbose
        ) as triton_client:
            try:
                # Establish stream
                triton_client.start_stream(
                    callback=partial(_infer_callback, results_queue),
                    stream_timeout=WORKER_API_TIMEOUT,
                )
                # Send request
                triton_client.async_stream_infer(
                    model_name=triton_model_name,
                    inputs=inputs,
                    # request_id=request_id, # FIXME, see https://github.com/triton-inference-server/tensorrtllm_backend/issues/305
                    enable_empty_final_response=True,
                    timeout=int(stream_timeout * 1000 * 1000),  # microsecond,
                )

                for i in range(max_new_tokens):
                    try:
                        # result: grpcclient.InferResult = (
                        #     user_data._completed_requests.get(timeout=2)
                        # )
                        # result = user_data._completed_requests.get()
                        # print("Got completed request", flush=True)
                        result: grpcclient.InferResult = await asyncio.wait_for(
                            results_queue.get(), timeout=3
                        )
                    except Exception as ex:
                        logging.warning(
                            f"Timeout to get infer result from server, request_id: {request_id}"
                        )
                        break

                    if type(result) == InferenceServerException:
                        if result.status() == "StatusCode.CANCELLED":
                            logging.warning(
                                f"Request is cancelled, request_id: {request_id}"
                            )
                            break
                        else:
                            logging.error(
                                f"Received an error from server, request_id: {request_id}, result: {str(result)}"
                            )
                            # print(result)
                            raise result

                    response = result.get_response()
                    # if not response.id:
                    #     raise ValueError(
                    #         "No response id found. Was a request_id provided?"
                    #     )

                    output_ids = result.as_numpy("output_ids")
                    # sequence_length = result.as_numpy("sequence_length")
                    if output_ids is None:
                        logging.warning(
                            f"Got cancellation response from server, request_id: {request_id}"
                        )
                        break

                    if return_log_probs:
                        cum_log_probs = result.as_numpy("cum_log_probs")
                        output_log_probs = result.as_numpy("output_log_probs")
                    if return_context_logits:
                        context_logits = result.as_numpy("context_logits")
                    if return_generation_logits:
                        generation_logits = result.as_numpy("generation_logits")

                    # Detect final response. Parameters are oneof and we expect bool_param
                    if (
                        response.parameters.get("triton_final_response") != None
                        and response.parameters.get("triton_final_response").bool_param
                    ):
                        logging.info(
                            f"Detect final response. triton_final_response: {response.parameters.get('triton_final_response')}, request_id: {request_id}"
                        )
                        response_stopped = True

                    # Finish stream event, which contains finish reason
                    if i == max_new_tokens - 1:
                        finish_reason = "length"
                        response_stopped = True
                    elif response_stopped:
                        finish_reason = "stop"
                    else:
                        finish_reason = None

                    tokens = list(output_ids[0][0])
                    actual_output_ids = actual_output_ids + tokens
                    # print(f"echo: {echo}, input_echo_len: {input_echo_len[0]}, input_ids: {input_ids}, output_ids: {output_ids}, actual_output_ids: {actual_output_ids}")

                    # These should be equal when input IDs are excluded from output
                    output_ids_w_prompt = actual_output_ids
                    if echo:
                        output_ids_wo_prompt = output_ids_w_prompt[input_echo_len[0] :]
                    else:
                        output_ids_wo_prompt = output_ids_w_prompt

                    prompt_tokens = input_ids_data.shape[1]
                    completion_tokens = len(output_ids_wo_prompt)
                    total_tokens = prompt_tokens + completion_tokens

                    # print(f"echo: {echo}, actual_output_ids: {actual_output_ids}, output_ids_w_prompt: {output_ids_w_prompt}, output_ids_wo_prompt: {output_ids_wo_prompt}")

                    # If cancelled, the number of output tokens should be less than request output length.
                    if (
                        stop_after_ms > 0
                        and len(output_ids_wo_prompt) >= request_output_len
                    ):
                        raise AssertionError(
                            "expect less than "
                            + str(request_output_len)
                            + " output tokens, got "
                            + str(len(output_ids_wo_prompt))
                        )

                    # skip to next token, except: first token, last token, every # token steps
                    ret = None
                    if (
                        is_first_token
                        or response_stopped
                        or completion_tokens % multi_token_steps == 0
                    ):
                        output_text = tokenizer.decode(
                            output_ids_wo_prompt,
                            skip_special_tokens=True,
                            spaces_between_special_tokens=False,
                        )

                        # if return_log_probs:
                        #     print(f"cum_log_probs: {cum_log_probs}")
                        #     print(f"output_log_probs: {output_log_probs}")

                        # if return_context_logits:
                        #     print(f"context_logits.shape: {context_logits.shape}")
                        #     print(f"context_logits: {context_logits}")

                        # if return_generation_logits:
                        #     print(f"generation_logits.shape: {generation_logits.shape}")
                        #     print(f"generation_logits: {generation_logits}")

                        actual_output_text = output_text
                        if echo:
                            actual_output_text = prompt + output_text

                        total_cost = time.time() - start_time
                        prompt_throughput = round(prompt_tokens / total_cost, 2)
                        completion_throughput = round(completion_tokens / total_cost, 2)

                        if is_first_token:
                            is_first_token = False
                            first_cost = total_cost

                        usage_info.total_tokens = total_tokens
                        ret = {
                            "text": actual_output_text,
                            "error_code": 0,
                            "model_version": model_version,
                            "usage": {
                                "first_cost": first_cost,
                                "cost": total_cost,
                                "prompt_tokens": prompt_tokens,
                                "completion_tokens": completion_tokens,
                                "total_tokens": total_tokens,
                                "prompt_throughput": prompt_throughput,
                                "completion_throughput": completion_throughput,
                            },
                            "cumulative_logprob": cum_log_probs.item(),
                            "finish_reason": None,  # only the last item set finish_reason value
                        }

                        if multi_token_steps > 1 and response_stopped:
                            # FIXME send chunk message with finish_reason value and empty content
                            # final delta content must be "" for Poly:
                            # data: {"id":"chatcmpl-YrIsNwd","object":"chat.completion.chunk","created":1706600988,"model":"gpt-35-turbo-16k","choices":[{"index":0,"delta":{},"finish_reason":"length"}]}
                            yield json.dumps(ret) + "\n"

                        ret["finish_reason"] = finish_reason
                        yield json.dumps(ret) + "\n"

                    if response_stopped:
                        logging.info(
                            f"infer stopped, request_id: {request_id}, params: {params}, params_real: {params_real}, result: {ret}"
                        )
                        break

            except Exception as e:
                err = "Encountered error: " + str(e)
                print(err)
                raise (e)

    async def generate(self, params):
        async for x in self.generate_stream(params):
            pass
        return json.loads(x[:-1])


app = FastAPI()

# add request_context_log middleware
app.add_middleware(RequestIdContextMiddleware)

default_exception_handler(app)

app.add_middleware(MetricsMiddleware)  # Trace HTTP server metrics
app.add_route("/metrics", metrics)  # Exposes HTTP metrics


def create_background_tasks(request_id, request_time):
    async def abort_request() -> None:
        # await engine.abort(request_id)
        logging.info(
            f"Abort request, infer_request_id: {request_id}, time_cost: {time.time() - request_time:.4f}s"
        )

    background_tasks = BackgroundTasks()
    # background_tasks.add_task(release_worker_semaphore)
    background_tasks.add_task(abort_request)
    return background_tasks


@app.post("/worker_generate_stream")
async def api_generate_stream(request: Request):
    params = await request.json()
    # await acquire_worker_semaphore()
    # TODO: get request id from api
    request_time = time.time()
    x_request_id = get_request_id()
    request_id = random_uuid()
    params["request_id"] = request_id
    logging.info(
        f"Received stream request, params: {params}, x_request_id: {x_request_id}, infer_request_id: {request_id}, uber_trace_id: {get_uber_trace_id()}"
    )
    generator = worker.generate_stream(params)
    background_tasks = create_background_tasks(request_id, request_time)
    return StreamingResponse(
        generator, media_type="application/x-ndjson", background=background_tasks
    )


@app.post("/worker_generate")
async def api_generate(request: Request):
    params = await request.json()
    # await acquire_worker_semaphore()
    request_time = time.time()
    x_request_id = get_request_id()
    request_id = random_uuid()
    params["request_id"] = request_id
    logging.info(
        f"Received request, params: {params}, x_request_id: {x_request_id}, infer_request_id: {request_id}, uber_trace_id: {get_uber_trace_id()}"
    )
    output = await worker.generate(params)
    # release_worker_semaphore()
    # await engine.abort(request_id)
    logging.info(
        f"Abort request, infer_request_id: {request_id}, time_cost: {time.time() - request_time:.4f}s"
    )
    return JSONResponse(output)


@app.post("/worker_get_status")
async def api_get_status(request: Request):
    return worker.get_status()


@app.post("/count_token")
async def api_count_token(request: Request):
    params = await request.json()
    return worker.count_token(params)


@app.post("/worker_get_conv_template")
async def api_get_conv(request: Request):
    return worker.get_conv_template()


@app.post("/model_details")
async def api_model_details(request: Request):
    return {"context_length": worker.context_len}


@app.get("/ready")
async def ready():
    request_time = time.time()
    x_request_id = get_request_id()
    params = {
        "model": "health_check",
        "max_new_tokens": 1,
        "prompt": "1+1=2,1+2=",
        "temperature": 0.1,
        "echo": True,
    }
    request_id = random_uuid()
    params["request_id"] = request_id
    logging.info(
        f"Received request, params: {params}, x_request_id: {x_request_id}, infer_request_id: {request_id}, uber_trace_id: {get_uber_trace_id()}"
    )
    output = await worker.generate(params)
    # release_worker_semaphore()
    # await engine.abort(request_id)
    logging.info(
        f"Abort request, infer_request_id: {request_id}, time_cost: {time.time() - request_time:.4f}s, result: {output}"
    )

    assert isinstance(output, dict)
    assert output.get("error_code") == 0

    expected_result = "1+1=2,1+2=3"
    if output.get("text") != expected_result:
        logging.warning(
            f"ready result error, infer_request_id: {request_id}, expected: {expected_result}, actual: {output.get('text')}"
        )

    return "succ"


parser = argparse.ArgumentParser()
parser.add_argument("--host", type=str, default="127.0.0.1")
parser.add_argument("--port", type=int, default=8080)
parser.add_argument("--workers", type=int, default=1)
# parser.add_argument("--worker-address", type=str, default="http://localhost:8080")
parser.add_argument("--controller-address", type=str, default="http://127.0.0.1:21001")
parser.add_argument("--model-path", type=str, default="lmsys/vicuna-7b-v1.5")
parser.add_argument("--lora-path", type=str, default="")
# TODO deprecated, remove in later version
# parser.add_argument(
#     "--model-names",
#     type=lambda s: s.split(","),
#     help="Optional display comma separated names",
# )
parser.add_argument("--limit-worker-concurrency", type=int, default=1024)
parser.add_argument("--no-register", action="store_true")
parser.add_argument("--num-gpus", type=int, default=1)
parser.add_argument("--multi-token-steps", type=int, default=5)
parser.add_argument(
    "--conv-template", type=str, default=None, help="Converation template."
)
parser.add_argument("--triton-address", type=str, default="127.0.0.1:8001")
args = parser.parse_args()
args.worker_address = f"http://{args.host}:{args.port}"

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

host = args.host
port = args.port
workers = args.workers

print(f"args: {args}")

worker = TrtWorker(
    controller_addr=args.controller_address,
    worker_addr=args.worker_address,
    worker_id=worker_id,
    model_path=args.model_path,
    model_names=args.model_names,
    limit_worker_concurrency=args.limit_worker_concurrency,
    no_register=args.no_register,
    conv_template=args.conv_template,
    multi_token_steps=args.multi_token_steps,
    triton_address=args.triton_address,
    lora_path=args.lora_path,
)

if __name__ == "__main__":
    uvicorn.run(
        "trt_worker:app",
        host=host,
        port=port,
        timeout_keep_alive=TIMEOUT_KEEP_ALIVE,
        log_config=LOGGING_CONFIG,
        workers=workers,
    )
