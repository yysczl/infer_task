import argparse
import json
import logging
import random
import time
from typing import Iterator, Optional

import requests
from test_build_request_common import gen_chat_prompt, gen_text_prompt, prompts, gen_chat_prompt_zrole, zrole_prompts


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
    return line.decode("utf-8")  # for non-stream mode


def parse_stream(rbody: Iterator[bytes]) -> Iterator[str]:
    _line = parse_stream_helper(line)
    if _line is not None:
        yield _line


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", type=str, default="http://10.106.240.11:8180")
    parser.add_argument("--server-type", choices=["zlm", "zrole"], default="zlm")
    parser.add_argument(
        "--api-type", type=str, choices=["chat", "text"], default="chat"
    )
    parser.add_argument("--duration", choices=["2s", "5s", "10s", "20s"], default="2s")
    parser.add_argument("--id", type=str, default=None)
    parser.add_argument("--stream", action='store_true')
    parser.add_argument(
        "--debug", type=bool, default=False, action=argparse.BooleanOptionalAction
    )
    args = parser.parse_args()

    server = args.server
    api_type = args.api_type
    duration: str = args.duration
    debug = args.debug
    id = args.id
    stream = args.stream
    model = None

    logging.info(f"(id: {id}, {duration}) Request arguments: {args}")

    if args.server_type == "zlm":
        prompt = random.choice(prompts[duration])
        model = "zlm-"
    elif args.server_type == "zrole":
        prompt = random.choice(zrole_prompts[duration])
        model = "zroleplay/AI"
    else:
        raise ValueError(f"invalid server_type value, {server_type}")

    if api_type == "chat":
        url = f"{server}/openai/v1/chat/completions?id={id}"
        if args.server_type == "zlm":
            payload = gen_chat_prompt(model=model, content=prompt, stream=stream)
        elif args.server_type == "zrole":
            payload = gen_chat_prompt_zrole(model=model, content=prompt, stream=stream)
    elif api_type == "text":
        url = f"{server}/openai/v1/completions?id={id}"
        payload = gen_text_prompt(model=model, content=prompt, stream=stream)
    else:
        raise ValueError(f"invalid api_type value, {api_type}")

    start_ts = time.time()
    try:
        ts = time.time()
        with requests.post(url, json=payload, stream=True, timeout=5) as response:
            if response.status_code != 200:
                logging.error(
                    f"(id: {id}, {duration}) Request failed. time cost: {round(time.time() - start_ts, 4)} sec, status: {response.status_code}, result: {response.content}"
                )

            content = ""
            for line in response.iter_lines():
                chunk = parse_stream_helper(line=line)
                if not chunk:
                    continue

                time_cost = time.time() - ts
                if time_cost > 4:
                    logging.warning(
                        f"(id: {id}, {duration}) Read longer than expected, time_cost: {round(time_cost, 4)}, content: {chunk}"
                    )
                ts = time.time()

                if debug:
                    logging.info(
                        f"(id: {id}, {duration}) (id: {id}, {duration}), time_cost: {round(time_cost, 4)}, content: {chunk}"
                    )

                if stream:
                    try:
                        if api_type == "chat":
                            chunk = json.loads(chunk)
                            if chunk["choices"][0]["delta"].get("role"):
                                continue
                            elif chunk["choices"][0]["finish_reason"] is not None:
                                continue
                            else:
                                chunk = chunk["choices"][0]["delta"]["content"]
                        else:
                            chunk = json.loads(chunk)["choices"][0]["text"]
                        content += chunk
                    except Exception as exc:
                        logging.error(
                            f"(id: {id}, {duration}) json decode failed, time_cost: {round(time_cost, 4)}, error: {str(exc)}, content: {chunk}"
                        )
                else:
                    content += chunk

            content = content.replace("\n", "\\n")
            logging.info(
                f"(id: {id}, {duration}) Request success. time cost: {round(time.time() - start_ts, 4)} sec, status: {response.status_code}, result: {content}\n"
            )
    except Exception as exc:
        logging.error(
            f"(id: {id}, {duration}) Request failed, time cost: {time.time()-start_ts:.2f}s. error: {exc}"
        )
