import argparse
import asyncio
import json
import logging
import random
import time

import httpx
from test_build_request_common import gen_worker_prompt, prompts


async def stream_request(url, payload, debug):
    headers = {"Content-Type": "application/json"}

    start_ts = time.time()
    try:
        ts = time.time()

        async with httpx.AsyncClient() as client:
            delimiter = b"\0"
            async with client.stream(
                "POST",
                url=url,
                headers=headers,
                json=payload,
                timeout=5,
            ) as response:
                response.raise_for_status()

                # content = await response.aread()
                chunk = ""
                content = ""
                content_type = response.headers.get("content-type")
                if content_type and str.lower(content_type) == "application/x-ndjson":
                    async for chunk in response.aiter_lines():
                        time_cost = time.time() - ts
                        if time_cost > 4:
                            logging.warning(
                                f"(id: {id}, {duration}) Read longer than expected, time_cost: {round(time_cost, 4)}, content: {chunk}"
                            )
                        ts = time.time()
                        if not chunk:
                            continue
                        if debug:
                            logging.info(
                                f"(id: {id}, {duration}) (id: {id}, {duration}), time_cost: {round(time_cost, 4)}, content: {chunk}"
                            )

                        try:
                            chunk = json.loads(chunk)
                            content = chunk["text"]
                        except Exception as exc:
                            logging.error(
                                f"(id: {id}, {duration}) json decode failed, error: {str(exc)}, content: {chunk}"
                            )
                else:
                    async for raw_chunk in response.aiter_raw():
                        time_cost = time.time() - ts
                        if time_cost > 4:
                            logging.warning(
                                f"(id: {id}, {duration}) Read longer than expected, time_cost: {round(time_cost, 4)}, content: {raw_chunk}"
                            )
                        ts = time.time()
                        for chunk in raw_chunk.split(delimiter):
                            if not chunk:
                                continue
                            if debug:
                                logging.info(
                                    f"(id: {id}, {duration}) (id: {id}, {duration}), time_cost: {round(time_cost, 4)}, content: {chunk}"
                                )

                            try:
                                chunk = json.loads(chunk)
                                content = chunk["text"]
                            except Exception as exc:
                                logging.error(
                                    f"(id: {id}, {duration}) json decode failed, error: {str(exc)}, content: {chunk}"
                                )

                content = content.replace("\n", "\\n")
                logging.info(
                    f"(id: {id}, {duration}) Request success. time cost: {round(time.time() - start_ts, 4)} sec, status: {response.status_code}, result: {content}\n"
                )
    except Exception as exc:
        logging.error(
            f"(id: {id}, {duration}) Request failed, time cost: {time.time()-start_ts:.2f}s. error: {exc}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    # parser.add_argument("--server", type=str, default="http://zlminferapi.zuoyebang.cc")
    parser.add_argument("--server", type=str, default="http://10.106.240.11:8108")
    parser.add_argument("--duration", choices=["2s", "5s", "10s", "20s"], default="2s")
    parser.add_argument("--id", type=str, default=None)
    parser.add_argument(
        "--debug", type=bool, default=False, action=argparse.BooleanOptionalAction
    )
    args = parser.parse_args()

    server = args.server
    duration: str = args.duration
    debug = args.debug
    id = args.id
    stream = True
    model = "zlm-v0.2-sft-chkpt-6144-6400-6656-6912-end"

    logging.info(f"(id: {id}, {duration}) Request arguments: {args}")

    prompt = random.choice(prompts[duration])
    seconds = int(duration.replace("s", ""))

    url = f"{server}/worker_generate_stream?id={id}"
    payload = gen_worker_prompt(
        model=model, content=prompt, stream=stream, seconds=seconds
    )
    asyncio.run(stream_request(url=url, payload=payload, debug=debug))
