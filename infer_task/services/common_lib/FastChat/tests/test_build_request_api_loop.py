import argparse
import json
import logging
import random
import time
import asyncio
import os
import warnings
import aiohttp
import traceback
import numpy as np
from dataclasses import dataclass, field
from datetime import datetime
from tqdm.asyncio import tqdm
import multiprocessing
from typing import AsyncGenerator, List, Optional, Tuple, Iterator
import requests
from test_build_request_common import gen_chat_prompt, gen_text_prompt, prompts, gen_chat_prompt_zrole, zrole_prompts
import sys

AIOHTTP_TIMEOUT = aiohttp.ClientTimeout(total=6 * 60 * 60)

@dataclass
class RequestFuncInput:
    prompt: str
    api_url: str
    output_len: int
    model: str


@dataclass
class RequestFuncOutput:
    generated_text: str = ""
    success: bool = False
    latency: float = 0.0
    ttft: float = 0.0  # Time to first token
    itl: List[float] = field(default_factory=list)  # List of inter-token latencies
    prompt_len: int = 0
    completion_tokens: int = 0
    error: str = ""


@dataclass
class BenchmarkMetrics:
    completed: int
    total_input: int
    total_output: int
    mean_input_len: int
    mean_output_len: int
    request_throughput: float
    input_throughput: float
    output_throughput: float
    mean_ttft_ms: float
    median_ttft_ms: float
    p99_ttft_ms: float
    mean_tpot_ms: float
    median_tpot_ms: float
    p99_tpot_ms: float
    mean_yzp_tpot_ms: float


def parse_stream_helper(line: bytes) -> Optional[str]:
    if line and line.startswith(b"data:"):
        if line.startswith(b"data: "):
            # SSE event may be valid when it contain whitespace
            line = line[len(b"data: ") :]
        else:
            line = line[len(b"data:") :]
        if line.strip() == b"[DONE]":
            # return here will cause GeneratorExit exception in urllib3
            # and it will close http connection with TCP Reset
            return None
        else:
            return line.decode("utf-8")
    return line.decode("utf-8")


def parse_stream(rbody: Iterator[bytes]) -> Iterator[str]:
    _line = parse_stream_helper(line)
    if _line is not None:
        yield _line


def generate_prompt(length: int):
    toks = ["一","二","三","四","五","六","七","八","九","零"]
    prompt = ""
    for _ in range(length):
        prompt += random.choice(toks)
    return prompt


def process_request(server, api_type, stream, model,
                    prompts, inc_tokens, base_prompt_len, max_prompt_len,
                    max_tokens, num_prompts, session_cnt, first_cost,
                    throughput, infer_token_latency):
    for _ in range(num_prompts):
        idx = random.randint(0, session_cnt - 1)
        prompt = prompts[idx]

        if api_type == "chat":
            url = f"{server}/openai/v1/chat/completions"
            payload = gen_chat_prompt(model=model, content=prompt, stream=stream, max_tokens=max_tokens)
        elif api_type == "text":
            url = f"{server}/openai/v1/completions"
            payload = gen_text_prompt(model=model, content=prompt, stream=stream, max_tokens=max_tokens)
        else:
            raise ValueError(f"invalid api_type value, {api_type}")

        start_ts = time.time()
        try:
            ts = time.time()
            with requests.post(url, json=payload, stream=True, timeout=100) as response:
                if response.status_code != 200:
                    logging.error(f"Request failed. time cost: {round(time.time() - start_ts, 4)} "
                                  f"sec, status: {response.status_code}, result: {response.content}")

                content = ""
                completion_tokens = 0
                for line in response.iter_lines():
                    chunk = parse_stream_helper(line=line)
                    if not chunk:
                        continue

                    time_cost = round(time.time() - ts, 4)
                    if content == "":
                        first_cost.append(time_cost)
                    else:
                        infer_token_latency.append(time_cost)
                    if time_cost > 4:
                        logging.warning(f"Read longer than expected, ", 
                                        f"time_cost: {time_cost}, content: {chunk}")
                    ts = time.time()

                    if stream:
                        try:
                            if api_type == "chat":
                                chunk = json.loads(chunk)
                                if chunk["choices"][0]["delta"].get("role"):
                                    continue
                                elif chunk["choices"][0]["finish_reason"] is not None:
                                    completion_tokens = chunk["usage"]["completion_tokens"]
                                    continue
                                else:
                                    chunk = chunk["choices"][0]["delta"]["content"]
                            else:
                                chunk = json.loads(chunk)["choices"][0]["text"]
                                completion_tokens = json.loads(chunk)["usage"]["completion_tokens"]
                            content += chunk
                        except Exception as exc:
                            logging.error(
                                f"Json decode failed, time_cost: {time_cost}, error: {str(exc)}, content: {chunk}"
                            )
                    else:
                        content += chunk

                total_time = time.time() - start_ts
                assert completion_tokens == max_tokens
                throughput.append(round(completion_tokens / total_time, 4))

        except Exception as exc:
            logging.error(
                f"Request failed, time cost: {time.time()-start_ts:.2f}s. error: {exc}"
            )
        prompts[idx] = prompts[idx] + random.choice(inc_tokens)
        if len(prompts[idx]) > max_prompt_len:
            prompts[idx] = generate_prompt(base_prompt_len)


def remove_prefix(text: str, prefix: str) -> str:
    if text.startswith(prefix):
        return text[len(prefix) :]
    return text


async def async_request_openai_chat_completions(
    request_func_input: RequestFuncInput,
    pbar: Optional[tqdm] = None,
) -> RequestFuncOutput:
    api_url = request_func_input.api_url
    assert api_url.endswith(
        "v1/chat/completions"
    ), "OpenAI Chat Completions API URL must end with 'v1/chat/completions'."

    async with aiohttp.ClientSession(timeout=AIOHTTP_TIMEOUT) as session:
        payload = {
            "model": request_func_input.model,
            "messages": [
                {
                    "role": "user",
                    "content": request_func_input.prompt,
                },
            ],
            "temperature": 1,
            "max_tokens": request_func_input.output_len,
            "stream": True,
        }

        headers = {
            "Content-Type": "application/json"
        }

        output = RequestFuncOutput()

        generated_text = ""
        ttft = 0.0
        st = time.perf_counter()
        most_recent_timestamp = st
        try:
            async with session.post(
                url=api_url, json=payload, headers=headers
            ) as response:
                if response.status == 200:
                    async for chunk_bytes in response.content:
                        chunk_bytes = chunk_bytes.strip()
                        if not chunk_bytes:
                            continue

                        chunk = remove_prefix(chunk_bytes.decode("utf-8"), "data: ")
                        if chunk == "[DONE]":
                            latency = time.perf_counter() - st
                        else:
                            timestamp = time.perf_counter()
                            data = json.loads(chunk)

                            delta = data["choices"][0]["delta"]
                            if delta.get("content", None):
                                # First token
                                if ttft == 0.0:
                                    ttft = time.perf_counter() - st
                                    output.ttft = ttft

                                # Decoding phase
                                else:
                                    output.itl.append(timestamp - most_recent_timestamp)

                                generated_text += delta["content"]
                                output.prompt_len = data["usage"]["prompt_tokens"]
                                output.completion_tokens = data["usage"]["completion_tokens"]

                            most_recent_timestamp = timestamp

                    output.generated_text = generated_text
                    output.success = True
                    output.latency = latency
                else:
                    output.error = response.reason or ""
                    output.success = False
        except Exception:
            output.success = False
            exc_info = sys.exc_info()
            output.error = "".join(traceback.format_exception(*exc_info))

    if pbar:
        pbar.update(1)
    return output


async def get_request(
    num_prompts: int,
    session_cnt: int,
    request_rate: float,
    max_prompt_len: int,
    inc_tokens,
    prompts
) -> AsyncGenerator[str, None]:
    assert len(prompts) == session_cnt
    for _ in range(num_prompts):
        idx = random.randint(0, session_cnt - 1)
        prompt = prompts[idx]
        yield prompt

        if request_rate == float("inf"):
            # If the request rate is infinity, then we don't need to wait.
            continue
        # Sample the request interval from the exponential distribution.
        #interval = np.random.exponential(1.0 / request_rate)
        interval = 1.0 / request_rate
        # The next request will be sent after the interval.
        await asyncio.sleep(interval)
        prompts[idx] = prompts[idx] + random.choice(inc_tokens)
        if len(prompts[idx]) > max_prompt_len:
            prompts[idx] = generate_prompt(base_prompt_len)


def calculate_metrics(
    outputs: List[RequestFuncOutput],
    dur_s: float
) -> Tuple[BenchmarkMetrics, List[int]]:
    actual_output_lens = []
    input_lens = []
    total_input = 0
    completed = 0
    tpots = []
    ttfts = []
    yzp_tpots = []
    for i in range(len(outputs)):
        if outputs[i].success:
            output_len = outputs[i].completion_tokens
            actual_output_lens.append(output_len)
            total_input += outputs[i].prompt_len
            input_lens.append(outputs[i].prompt_len)
            if output_len > 1:
                tpots.append(
                    (outputs[i].latency - outputs[i].ttft) / (output_len - 1))
                yzp_tpots.append(outputs[i].latency / output_len)
            ttfts.append(outputs[i].ttft)
            completed += 1
        else:
            actual_output_lens.append(0)

    metrics = BenchmarkMetrics(
        completed=completed,
        total_input=total_input,
        total_output=sum(actual_output_lens),
        mean_input_len=np.median(input_lens or 0),
        mean_output_len=np.median(actual_output_lens or 0),
        request_throughput=completed / dur_s,
        input_throughput=total_input / dur_s,
        output_throughput=sum(actual_output_lens) / dur_s,
        mean_ttft_ms=np.mean(ttfts or 0) *
        1000,  # ttfts is empty if streaming is not supported by backend
        median_ttft_ms=np.median(ttfts or 0) * 1000,
        p99_ttft_ms=np.percentile(ttfts or 0, 99) * 1000,
        mean_tpot_ms=np.mean(tpots) * 1000,
        median_tpot_ms=np.median(tpots) * 1000,
        p99_tpot_ms=np.percentile(tpots, 99) * 1000,
        mean_yzp_tpot_ms=np.mean(yzp_tpots) * 1000
    )

    return metrics, actual_output_lens


async def benchmark_qps(
    api_url: str,
    api_type: str,
    model_id: str,
    request_rate: float,
    disable_tqdm: bool,
    max_prompt_len: int,
    max_tokens: int,
    num_prompts: int,
    session_cnt: int,
    inc_tokens,
    prompts
):

    print(f"Traffic request rate: {request_rate}")
    pbar = None if disable_tqdm else tqdm(total=num_prompts)

    benchmark_start_time = time.perf_counter()
    tasks = []
    async for prompt in get_request(
        num_prompts, session_cnt, request_rate, max_prompt_len, inc_tokens, prompts):
        if api_type == "chat":
            url = f"{server}/openai/v1/chat/completions"
            payload = gen_chat_prompt(model=model, content=prompt, stream=stream, max_tokens=max_tokens)
        elif api_type == "text":
            url = f"{server}/openai/v1/completions"
            payload = gen_text_prompt(model=model, content=prompt, stream=stream, max_tokens=max_tokens)
        else:
            raise ValueError(f"invalid api_type value, {api_type}")
        request_func_input = RequestFuncInput(
            model=model_id,
            prompt=prompt,
            api_url=url,
            output_len=max_tokens,
        )
        tasks.append(
            asyncio.create_task(
                async_request_openai_chat_completions(
                    request_func_input=request_func_input, pbar=pbar)))
    outputs: List[RequestFuncOutput] = await asyncio.gather(*tasks)

    if not disable_tqdm:
        pbar.close()

    benchmark_duration = time.perf_counter() - benchmark_start_time

    metrics, actual_output_lens = calculate_metrics(
        outputs=outputs,
        dur_s=benchmark_duration,
    )

    print("{s:{c}^{n}}".format(s=' Serving Benchmark Result ', n=50, c='='))
    print("{:<40} {:<10}".format("Successful requests:", metrics.completed))
    print("{:<40} {:<10.2f}".format("Benchmark duration (s):", benchmark_duration))
    print("{:<40} {:<10}".format("Total input tokens:", metrics.total_input))
    print("{:<40} {:<10}".format("Total generated tokens:", metrics.total_output))
    print("{:<40} {:<10}".format("Mean input token:", metrics.mean_input_len))
    print("{:<40} {:<10}".format("Mean generated tokens:", metrics.mean_output_len))
    print("{:<40} {:<10.2f}".format("Request throughput (req/s):", metrics.request_throughput))
    print("{:<40} {:<10.2f}".format("Input token throughput (tok/s):", metrics.input_throughput))
    print("{:<40} {:<10.2f}".format("Output token throughput (tok/s):", metrics.output_throughput))

    print("{s:{c}^{n}}".format(s='Time to First Token', n=50, c='-'))
    print("{:<40} {:>10.2f}".format("Mean TTFT (ms):", metrics.mean_ttft_ms))
    print("{:<40} {:>10.2f}".format("Median TTFT (ms):", metrics.median_ttft_ms))
    print("{:<40} {:>10.2f}".format("P99 TTFT (ms):", metrics.p99_ttft_ms))

    print("{s:{c}^{n}}".format(s='Time per Output Token (excl. 1st token)', n=50, c='-'))
    print("{:<40} {:>10.2f} {:>10.2f} tok/s".format("Mean TPOT (ms):", metrics.mean_tpot_ms, 1000/metrics.mean_tpot_ms))
    print("{:<40} {:>10.2f} {:>10.2f} tok/s".format("Mean yzp TPOT (ms):", metrics.mean_yzp_tpot_ms, 1000/metrics.mean_yzp_tpot_ms))
    print("{:<40} {:>10.2f} {:>10.2f} tok/s".format("Median TPOT (ms):", metrics.median_tpot_ms, 1000/metrics.median_tpot_ms))
    print("{:<40} {:>10.2f} {:>10.2f} tok/s".format("P99 TPOT (ms):", metrics.p99_tpot_ms, 1000/metrics.p99_tpot_ms))
    print("=" * 50)

    result = {
        "duration": benchmark_duration,
        "completed": metrics.completed,
        "total_input_tokens": metrics.total_input,
        "total_output_tokens": metrics.total_output,
        "request_throughput": metrics.request_throughput,
        "input_throughput": metrics.input_throughput,
        "output_throughput": metrics.output_throughput,
        "mean_ttft_ms": metrics.mean_ttft_ms,
        "median_ttft_ms": metrics.median_ttft_ms,
        "p99_ttft_ms": metrics.p99_ttft_ms,
        "mean_tpot_ms": metrics.mean_tpot_ms,
        "median_tpot_ms": metrics.median_tpot_ms,
        "p99_tpot_ms": metrics.p99_tpot_ms,
        "input_lens": [output.prompt_len for output in outputs],
        "output_lens": actual_output_lens,
        "ttfts": [output.ttft for output in outputs],
        "itls": [output.itl for output in outputs],
        "generated_texts": [output.generated_text for output in outputs],
        "errors": [output.error for output in outputs],
    }
    return result



if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", type=str, default="http://10.106.240.11:8180")
    parser.add_argument("--api-type", type=str, choices=["chat", "text"], default="chat")
    parser.add_argument("--request-mode", type=str, choices=["thread", "qps"], default="thread")
    parser.add_argument("--num-prompts", type=int, default=500)
    parser.add_argument("--session-cnt", type=int, default=1)
    parser.add_argument("--session-gap", type=int, default=15)
    parser.add_argument("--base-prompt-len", type=int, default=500)
    parser.add_argument("--inc-len", type=int, default=100)
    parser.add_argument("--max-prompt-len", type=int, default=3500)
    parser.add_argument("--max-new-tokens", type=int, default=60)
    parser.add_argument("--thread", type=int, default=1)
    parser.add_argument("--request-rate", type=float, default=1.0)
    args = parser.parse_args()

    server = args.server
    api_type = args.api_type
    request_mode = args.request_mode
    session_cnt = args.session_cnt
    stream = True
    model = "zlm-v"
    thread = args.thread
    request_rate = args.request_rate
    if request_mode == "qps":
        # session_gap refers to average message gap(s) for each user and each role
        session_cnt = int(args.session_gap * request_rate)
    num_prompts = args.num_prompts

    max_tokens = args.max_new_tokens
    base_prompt_len = args.base_prompt_len
    max_prompt_len = args.max_prompt_len
    inc_len = args.inc_len
    # To balance request's prompt length
    chunk_len = (max_prompt_len - base_prompt_len) // session_cnt
    manager = multiprocessing.Manager()
    prompts = manager.list()
    for i in range(session_cnt):
        prompts.append(generate_prompt(base_prompt_len + chunk_len * i))
    # For increment
    inc_tokens = [generate_prompt(inc_len) for _ in range(100)]

    if request_mode == "thread":
        first_cost = manager.list()
        throughput = manager.list()
        qps = manager.list()
        infer_token_latency = manager.list()

        init_time = time.time()
        processes = []
        for _ in range(thread):
            p = multiprocessing.Process(
                target=process_request, 
                args=(server, api_type, stream, model,
                      prompts, inc_tokens, base_prompt_len, max_prompt_len,
                      max_tokens, num_prompts, session_cnt, first_cost,
                      throughput, infer_token_latency))
            processes.append(p)
            p.start()

        for p in processes:
            p.join()

        time_total = time.time() - init_time
        qps = round(num_prompts * thread / time_total, 4)
        avg_req_throughput = sum(throughput) / len(throughput)
        first_cost_p95 = sorted(first_cost)[int(len(first_cost) * 0.95)]
        first_cost_avg = sum(first_cost) / len(first_cost)
        avg_infer_token_latency = sum(infer_token_latency) / len(infer_token_latency) / 5

        print(f"Session: {session_cnt} thread: {thread} Throughput: {avg_req_throughput} QPS: {qps} first_cost_p95: {first_cost_p95} first_cost_avg: {first_cost_avg}  infer_token_latency: {avg_infer_token_latency}")
    
    elif request_mode == "qps":
        benchmark_result = asyncio.run(
            benchmark_qps(
                api_url=server,
                api_type=api_type,
                model_id=model,
                request_rate=request_rate,
                disable_tqdm=False,
                max_prompt_len=max_prompt_len,
                max_tokens=max_tokens,
                num_prompts=num_prompts,
                session_cnt=session_cnt,
                inc_tokens=inc_tokens,
                prompts=prompts
            ))

        result_json = {}

        # Setup
        current_dt = datetime.now().strftime("%Y%m%d-%H%M%S")
        result_json["date"] = current_dt
        result_json["model_id"] = model
        result_json["num_prompts"] = num_prompts

        # Traffic
        result_json["request_rate"] = (
            args.request_rate if args.request_rate < float("inf") else "inf")

        # Merge with benchmark result
        result_json = {**result_json, **benchmark_result}
        print(result_json)

        # Save to file
        # base_model_id = model_id.split("/")[-1]
        # file_name = f"{backend}-{args.request_rate}qps-{base_model_id}-{current_dt}.json"  #noqa
        # if args.result_dir:
        #     file_name = os.path.join(args.result_dir, file_name)
        # with open(file_name, "w") as outfile:
        #     json.dump(result_json, outfile)



