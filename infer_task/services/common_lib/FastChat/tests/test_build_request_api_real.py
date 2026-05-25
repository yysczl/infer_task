import argparse
import json
import logging
import random
import time
import requests
import sys
from typing import Iterator, Optional
from transformers import AutoTokenizer


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)


def get_online_text_prompt(model, test_file, adapter_name: Optional[str] = None, max_tokens=512, stream=False):
    filename = test_file
    with open(filename, 'r', encoding='utf-8') as f:
        for line in f.readlines():
            yield {
                "model": model,
                "prompt": line[34: -1],
                "temperature": 1.0,
                "top_p": 0.7,
                "echo": False,
                "stream": stream,
                "max_tokens": max_tokens,
                "adapter_name": adapter_name
            }


def parse_stream_helper(line: bytes) -> Optional[str]:
    if line and line.startswith(b"data:"):
        if line.startswith(b"data: "):
            line = line[len(b"data: ") :]
        else:
            line = line[len(b"data:") :]
        if line.strip() == b"[DONE]":
            return None
        else:
            return line.decode("utf-8")
    return line.decode("utf-8")


def parse_stream(rbody: Iterator[bytes]) -> Iterator[str]:
    _line = parse_stream_helper(line)
    if _line is not None:
        yield _line


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", type=str, default="http://10.106.240.11:8180")
    parser.add_argument("--model-name", type=str, default="zroleplay")
    parser.add_argument("--test-file", type=str, default="./zrole_1w.csv")
    parser.add_argument(
        "--api-type", type=str, choices=["text"], default="text")
    parser.add_argument("--tokenizer", type=str, default=None)
    parser.add_argument("--adapter-name", type=str, default=None)
    parser.add_argument("--max-tokens", type=int, default=512)
    args = parser.parse_args()

    tokenizer_path = args.tokenizer
    tokenizer = AutoTokenizer.from_pretrained(tokenizer_path, use_fast=False)
    tokenizer.pad_token = tokenizer.eos_token
    server = args.server
    stream = True
    model = args.model_name
    #if args.server_type == "zlm":
    #    import random
    #    number = random.randint(1, 100)
    #    if 1 <= number <= 70:
    #        model = "zlm-v2.3.0"
    #    elif 71 <= number <= 90:
    #        model = "zlm-v2.3.1"
    #    elif 91 <= number <= 98:
    #        model = "zlm-v5.1.0"
    #    else:
    #        model = "zlm-v5.2.1"

    url = f"{server}/openai/v1/completions"
    for payload in get_online_text_prompt(model, args.test_file, args.adapter_name,
                                          max_tokens=args.max_tokens, stream=True):
        start_ts = time.time()
        try:
            ts = time.time()
            with requests.post(url, json=payload, stream=True, timeout=5) as response:
                if response.status_code != 200:
                    logging.error(
                        f"Request failed. Status: {response.status_code}, result: {response.content}"
                    )

                content = ""
                if True:
                    for line in response.iter_lines():
                        chunk = parse_stream_helper(line=line)
                        if not chunk:
                            continue

                        time_cost = time.time() - ts
                        if time_cost > 4:
                            logging.warning(
                                f"Read longer than expected, time_cost: {round(time_cost, 4)}, content: {chunk}"
                            )
                        ts = time.time()

                        if stream:
                            try:
                                chunk = json.loads(chunk)["choices"][0]["text"]
                                content += chunk
                            except Exception as exc:
                                logging.error(
                                    f"Json decode failed, time_cost: {round(time_cost, 4)}, error: {str(exc)}, content: {chunk}"
                                )
                        else:
                            content += chunk

                content = content.replace("\n", "\\n")
                batch_sequences = [content]
                total_time = round(time.time() - start_ts, 4)
                batch_tokens = tokenizer(batch_sequences, padding=True, truncation=True, max_length=8192)
                throughput = len(batch_tokens["input_ids"][0]) / total_time
                output_tokens = len(batch_tokens["input_ids"][0])
                p_seq = [payload["prompt"]]
                p_seq_tokens = tokenizer(p_seq, padding=True, truncation=True, max_length=8192)
                input_token_cnt = len(p_seq_tokens["input_ids"][0])
                logging.info(
                    f"Request success. time cost: {total_time} sec, status: {response.status_code}, result: {content}, output_tokens: {output_tokens}, input_tokens: {input_token_cnt}, throughput: {throughput}"
                )

        except Exception as exc:
            logging.error(
                f"Request failed, time cost: {time.time()-start_ts:.2f}s. error: {exc}"
            )
