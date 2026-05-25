import argparse
import logging
import random
import time

import openai
from test_build_request_common import prompts

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    # parser.add_argument("--server", type=str, default="http://zlminferapi.zuoyebang.cc")
    parser.add_argument("--server", type=str, default="http://10.106.240.11:8180")
    parser.add_argument(
        "--api-type", type=str, choices=["chat", "text"], default="chat"
    )
    parser.add_argument("--duration", choices=["2s", "5s", "10s", "20s"], default="2s")
    parser.add_argument("--id", type=str, default=None)
    parser.add_argument(
        "--debug", type=bool, default=False, action=argparse.BooleanOptionalAction
    )
    args = parser.parse_args()

    server = args.server
    api_type = args.api_type
    duration: str = args.duration
    debug = args.debug
    id = args.id
    stream = True
    model = "zlm-v0.2-sft-chkpt-6144-6400-6656-6912-end"

    max_tokens = 512
    timeout = 5

    logging.info(f"(id: {id}, {duration}) Request arguments: {args}")

    openai.api_key = "change_me"
    openai.api_base = f"{server}/openai/v1"
    # openai.api_type = "azure"

    # Example of an OpenAI ChatCompletion request with stream=True
    # https://platform.openai.com/docs/guides/chat

    # record the time before the request is sent
    start_time = time.time()

    prompt = random.choice(prompts[duration])
    seconds = int(duration.replace("s", ""))

    # create variables to collect the stream of chunks
    collected_chunks = []
    collected_messages = []

    try:
        if api_type == "text":
            response = openai.Completion.create(
                model=model,
                prompt=prompt,
                temperature=0.7,
                stream=True,  # this time, we set stream=True
                max_tokens=max_tokens,
                request_timeout=timeout,
            )
            # iterate through the stream of events
            for chunk in response:
                chunk_time = time.time() - start_time
                collected_chunks.append(chunk)  # save the event response
                chunk_message = chunk["choices"][0].get("text", "").replace("\n", "\\n")
                collected_messages.append(chunk_message)  # save the message
                if debug:
                    logging.info(
                        f"(id: {id}, {duration}) Message received {chunk_time:.2f} seconds after request: {chunk_message}"
                    )  # print the delay and text

        else:
            response = openai.ChatCompletion.create(
                model=model,
                messages=[
                    {
                        "role": "user",
                        # "content": "Count to 100, with a comma between each number and no newlines. E.g., 1, 2, 3, ...",
                        "content": prompt,
                    }
                ],
                temperature=0.7,
                max_tokens=max_tokens,
                stream=True,  # again, we set stream=True
                request_timeout=timeout,
            )
            # iterate through the stream of events
            for chunk in response:
                chunk_time = time.time() - start_time
                collected_chunks.append(chunk)  # save the event response
                chunk_message = (
                    chunk["choices"][0]["delta"].get("content", "").replace("\n", "\\n")
                )
                collected_messages.append(chunk_message)  # save the message
                if debug:
                    logging.info(
                        f"(id: {id}, {duration}) Message received {chunk_time:.2f} seconds after request: {chunk_message}"
                    )  # print the delay and text

        # print the time delay and text received
        full_reply_content = "".join([m for m in collected_messages])
        logging.info(
            f"(id: {id}, {duration}) Full conversation received {chunk_time:.2f} seconds after request, content: {full_reply_content}"
        )
    except Exception as exc:
        logging.error(
            f"(id: {id}, {duration}) Request failed, time cost: {time.time()-start_time:.2f}s. error: {exc}"
        )
