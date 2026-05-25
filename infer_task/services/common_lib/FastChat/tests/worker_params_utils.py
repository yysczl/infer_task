import aiohttp
import logging
import json
import random
from typing import (Annotated, Any, AsyncGenerator, Dict, Generator, List,
                    Optional, Union)
from fastchat.constants import WORKER_TINY_API_TIMEOUT, ErrorCode
from fastchat.conversation import Conversation, SeparatorStyle

# TODO 应该和openai_api_server.py里的代码同步，后续可以抽出一个方法来共用

logger = logging.getLogger(__name__)
conv_template_map={}

fetch_timeout = aiohttp.ClientTimeout(total=WORKER_TINY_API_TIMEOUT)
async def fetch_remote(
        url, pload=None, name=None, headers=None):
    try:
        request_headers = {
            "User-Agent": "OpenAI API Server",
        }
        if headers:
            request_headers.update(headers)
        async with aiohttp.ClientSession(
                timeout=fetch_timeout, headers=request_headers) as session:
            async with session.post(url, json=pload) as response:
                chunks = []
                if response.status != 200:
                    err_info = json.dumps({
                        "text": f"{response}",
                        "x-request-id": request_headers["x-request-id"],
                        "x_bd_logid": request_headers["x_bd_logid"],
                        "tracecode": request_headers["tracecode"],
                        "Uber-Trace-Id": request_headers["Uber-Trace-Id"]
                    })
                    logging.error(f"Fetch info from worker failed: {err_info}")
                    raise ValueError(f"Fetch info from worker failed: {response}")
                async for chunk, _ in response.content.iter_chunks():
                    chunks.append(chunk)
            output = b"".join(chunks)
        if name is not None:
            res = json.loads(output)
            if name != "":
                res = res[name]
            return res
        return output

    except Exception as e:
        err_info = json.dumps({
            "text": f"An unexpected error occurred: {str(e)}",
            "error_code": ErrorCode.INTERNAL_ERROR,
            "x-request-id": request_headers["x-request-id"],
            "x_bd_logid": request_headers["x_bd_logid"],
            "tracecode": request_headers["tracecode"],
            "Uber-Trace-Id": request_headers["Uber-Trace-Id"]
        })
        logging.error(f"Fetch info from worker failed: {err_info}")
        raise ValueError(f"Fetch info from worker failed: {str(e)}")

async def get_conv(model_name: str, worker_addr: str):
    model_name = model_name.split('/')[0]
    conv_template = conv_template_map.get((worker_addr, model_name))
    if conv_template is None:
        conv_template = await fetch_remote(
            worker_addr + "/worker_get_conv_template",
            {"model": model_name},
            "conv"
        )
        conv_template_map[(worker_addr, model_name)] = conv_template

        logging.info(f"api cached: /worker_get_conv_template, conv_template: {conv_template}")
        assert (conv_template is not None and type(conv_template) is dict)
        conv_template_map[(worker_addr, model_name)] = conv_template

    return conv_template

async def get_gen_params(
    model_name: str,
    worker_addr: str,
    messages: Union[str, List[Dict[str, str]]],
    *,
    temperature: float,
    top_p: float,
    max_tokens: Optional[int] = 100,
    echo: Optional[bool] = False,
    logprobs: Optional[Union[bool, int]] = None,
    stream: Optional[bool] = True,
    stop: Optional[Union[str, List[str]]] = None,
    repetition_penalty: float = None,
    len_penalty: float = None,
    presence_penalty: Optional[float] = None,
    frequency_penalty: Optional[float] = None,
    adapter_name: Optional[str] = None,
    enable_thinking: Optional[bool] = False,
    system_ext: Optional[dict] = None
) -> Dict[str, Any]:
    conv = await get_conv(model_name, worker_addr)
    conv = Conversation(
        name=conv["name"],
        system_template=conv["system_template"],
        system_message=conv["system_message"],
        roles=conv["roles"],
        messages=list(conv["messages"]),  # prevent in-place modification
        offset=conv["offset"],
        sep_style=SeparatorStyle(conv["sep_style"]),
        sep=conv["sep"],
        sep2=conv["sep2"],
        stop_str=conv["stop_str"],
        stop_token_ids=conv["stop_token_ids"],
    )

    prompt = None
    if isinstance(messages, str):
        prompt = messages
    elif system_ext is None:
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
    else:
        # message is not str (not text request), system_ext is not None,
        # so use prompt builder.
        system_ext["messages"] = messages


    if max_tokens is None:
        max_tokens = 512
    gen_params = {
        "random_seed": random.randint(0, 1000),
        "model": model_name,
        "prompt": prompt,
        "messages": messages, # 始终透传 messages
        "system_ext": system_ext,
        "temperature": temperature,
        "top_p": top_p,
        "max_new_tokens": max_tokens,
        "echo": echo,
        "logprobs": logprobs,
        "stream": stream,
        "repetition_penalty": repetition_penalty,
        "len_penalty": len_penalty,
        "presence_penalty": presence_penalty,
        "frequency_penalty": frequency_penalty,
        "adapter_name": adapter_name,
        "enable_thinking": enable_thinking,
    }

    if not stop:
        gen_params.update(
            {"stop": conv.stop_str, "stop_token_ids": conv.stop_token_ids}
        )
    else:
        gen_params.update({"stop": stop})

    # TODO API call refactor
    gen_params["repetition_penalty"] = None
    gen_params["len_penalty"] = None
    gen_params["presence_penalty"] = None
    gen_params["frequency_penalty"] = None

    model_name = model_name.split('/')[0]
    model_name = model_name.lower()
    if model_name.startswith("zroleplay"):
        if gen_params["repetition_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["repetition_penalty"] = 1.0
        if gen_params["len_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["len_penalty"] = 1.0
        if gen_params["presence_penalty"] is None:
            gen_params["presence_penalty"] = 1.2
        if gen_params["frequency_penalty"] is None:
            gen_params["frequency_penalty"] = 1.2
    elif model_name == "zlm" or model_name.startswith("zlm"):
        if gen_params["repetition_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["repetition_penalty"] = 1.0
        if gen_params["len_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["len_penalty"] = 1.0
        if gen_params["presence_penalty"] is None:
            gen_params["presence_penalty"] = 0
        if gen_params["frequency_penalty"] is None:
            gen_params["frequency_penalty"] = 0
    elif model_name.startswith("aizuowen-strategy"):
        if gen_params["repetition_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["repetition_penalty"] = 1.0
        if gen_params["len_penalty"] is None: # doesn't assign to vllm, default 1.0 in vllm
            gen_params["len_penalty"] = 1.0
        if gen_params["presence_penalty"] is None:
            gen_params["presence_penalty"] = 0
        if gen_params["frequency_penalty"] is None:
            gen_params["frequency_penalty"] = 0
    else:
        logger.error(f"FIXME: default parameter values, model_name: {model_name}")

    logger.info(f"get_gen_params result - conv: {conv.name}, params: {gen_params}")

    return gen_params