from pydantic_settings import BaseSettings
# from fastchat.serve.model_worker import (
#     ModelWorker,
#     acquire_model_semaphore,
#     create_background_tasks,
# )
import fastapi
from fastapi.middleware.cors import CORSMiddleware
from fastapi import HTTPException

import logging
import uvicorn
import asyncio
import argparse
from fastchat.model.model_adapter import load_model, add_model_args
from rich import print
import fastapi
import uuid
from fastchat.utils import build_logger, pretty_print_semaphore
import os
import httpx
import shortuuid
import json
import re
import requests
from dataclasses import asdict

from fastchat.serve.app import init_worker
from fastchat.conversation import Conversation, SeparatorStyle
from typing import Generator, Optional, Union, Dict, List, Any
from fastapi import FastAPI, Request, BackgroundTasks
from fastchat.constants import (
    WORKER_API_TIMEOUT,
    WORKER_TINY_API_TIMEOUT,
    WORKER_API_EMBEDDING_BATCH_SIZE,
    ErrorCode,
    SERVER_ERROR_MSG,
    INPUT_CHAR_LEN_LIMIT,
    CONVERSATION_LIMIT_MSG,
    CONVERSATION_LEN_LIMIT,
)
from fastapi.responses import StreamingResponse, JSONResponse
from fastapi.exceptions import RequestValidationError

# from fastchat.model.model_adapter import get_conversation_template
from pydantic import BaseModel, Field
from typing import Literal, Optional, List, Dict, Any, Union
from fastchat.protocol.openai_api_protocol import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionResponseStreamChoice,
    ChatCompletionStreamResponse,
    ChatMessage,
    ChatCompletionResponseChoice,
    CompletionRequest,
    CompletionResponse,
    CompletionResponseChoice,
    DeltaMessage,
    CompletionResponseStreamChoice,
    CompletionStreamResponse,
    EmbeddingsRequest,
    EmbeddingsResponse,
    ErrorResponse,
    ModelCard,
    ModelList,
    ModelPermission,
    TokenCheckRequest,
    TokenCheckResponse,
    UsageInfo,
)
from fastchat.serve.triton_worker_util import (
    TritonModelWorker
)
from pylib.fastapi import AsyncClientWithRequestId
from pylib.zlog.logger import LOGGING_CONFIG
logger = logging.getLogger(__name__)


# app_settings = ChatbotAppSettings()
# from app import chatbot_app_settings as app_settings
class AppSettings(BaseSettings):
    # The address of the model controller.
    controller_address: str = "http://localhost:21001"
    api_keys: Optional[List[str]] = None
    worker_address: str = ""
    model_name: Optional[str] = None

app_settings = AppSettings()

app = fastapi.FastAPI()
headers = {"User-Agent": "ZLM Chatbot Server"}
# logger = build_logger("zlm_chatbot", f"./logs/zlm_chatbot_server.log")
# from app import logger


def create_error_response(code: int, message: str) -> JSONResponse:
    return JSONResponse(
        ErrorResponse(message=message, code=code).dict(), status_code=400
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    return create_error_response(ErrorCode.VALIDATION_TYPE_ERROR, str(exc))


# openai end

async def _get_worker_address(model_name: str, client: httpx.AsyncClient) -> str:
    """
    Get worker address based on the requested model

    :param model_name: The worker's model name
    :param client: The httpx client to use
    :return: Worker address from the controller
    :raises: :class:`ValueError`: No available worker for requested model
    """
    if app_settings.worker_address:
        worker_addr =  app_settings.worker_address
    else:
        controller_address = app_settings.controller_address

        ret = await client.post(
            controller_address + "/get_worker_address", json={"model": model_name}
        )
        worker_addr = ret.json()["address"]
    # No available worker
    if worker_addr == "":
        raise ValueError(f"No available worker for {model_name}")

    logger.debug(f"model_name: {model_name}, worker_addr: {worker_addr}")
    return worker_addr


async def check_model(request) -> Optional[JSONResponse]:
    ret = None
    if app_settings.worker_address:
        # TODO check model on models
        return ret
    else:
        controller_address = app_settings.controller_address
        async with AsyncClientWithRequestId() as client:
            models_ret = await client.post(controller_address + "/list_models")
            models = models_ret.json()["models"]
    model_name = request.model.split('/')[0]
    if model_name not in models:
        ret = create_error_response(
            ErrorCode.INVALID_MODEL,
            f"Only {'&&'.join(models)} allowed now, your model {request.model}",
        )
    return ret


async def check_length(
    request, prompt, max_tokens, worker_addr, client: httpx.AsyncClient
):
    response = await client.post(
        worker_addr + "/model_details",
        timeout=WORKER_TINY_API_TIMEOUT,
    )
    context_len = response.json()["context_length"]

    response = await client.post(
        worker_addr + "/count_token",
        json={"prompt": prompt},
        timeout=WORKER_TINY_API_TIMEOUT,
    )
    token_num = response.json()["count"]

    if token_num + max_tokens > context_len:
        return create_error_response(
            ErrorCode.CONTEXT_OVERFLOW,
            f"This model's maximum context length is {context_len} tokens. "
            f"However, you requested {max_tokens + token_num} tokens "
            f"({token_num} in the messages, "
            f"{max_tokens} in the completion). "
            f"Please reduce the length of the messages or completion.",
        )
    else:
        return None


async def get_conv(model_name: str, worker_addr: str):
    async with AsyncClientWithRequestId() as client:
        response = await client.post(
            worker_addr + "/worker_get_conv_template",
            headers=headers,
            json={"model": model_name},
            timeout=WORKER_API_TIMEOUT,
        )
        conv_template = response.json()["conv"]
        return conv_template


class ChatStreamRequest(BaseModel):
    model: Optional[str] = None
    intent: str
    character: Optional[str] = None
    messages: Union[str, List[Dict[str, str]]]
    stream: Optional[bool] = True
    # extension fields
    temperature: Optional[float] = 0.7
    top_p: Optional[float] = 1.0
    n: Optional[int] = 1
    max_tokens: Optional[int] = None
    stop: Optional[Union[str, List[str]]] = None
    presence_penalty: Optional[float] = 0.0
    frequency_penalty: Optional[float] = 0.0
    user: Optional[str] = None


def check_requests(request) -> Optional[JSONResponse]:
    # Check all params
    if request.max_tokens is not None and request.max_tokens <= 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.max_tokens} is less than the minimum of 1 - 'max_tokens'",
        )
    if request.messages is not None and len(request.messages) <= 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"messages is empty'",
        )
    if request.n is not None and request.n <= 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.n} is less than the minimum of 1 - 'n'",
        )
    if request.temperature is not None and request.temperature < 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.temperature} is less than the minimum of 0 - 'temperature'",
        )
    if request.temperature is not None and request.temperature > 2:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.temperature} is greater than the maximum of 2 - 'temperature'",
        )
    if request.top_p is not None and request.top_p < 0:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.top_p} is less than the minimum of 0 - 'top_p'",
        )
    if request.top_p is not None and request.top_p > 1:
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.top_p} is greater than the maximum of 1 - 'temperature'",
        )
    if request.stop is not None and (
        not isinstance(request.stop, str) and not isinstance(request.stop, list)
    ):
        return create_error_response(
            ErrorCode.PARAM_OUT_OF_RANGE,
            f"{request.stop} is not valid under any of the given schemas - 'stop'",
        )

    return None


from fastchat.conversation import (
    get_conv_template,
    CONV_NAME_ZLM,
    CONV_NAME_ZLM_CHAT,
    CONV_NAME_ZLM_RP_YAYA,
    CONV_NAME_ZLM_RP_FUDAO,
    CONV_NAME_ZLM_RP_LUOXIANG,
)

def get_conversation_template(intent, character, model_name):
    conv_name = CONV_NAME_ZLM_CHAT

    if intent == INTENT_ROLE_PLAY:
        if character == ROLE_PLAY_CHARACTER_FUDAO:
            conv_name = CONV_NAME_ZLM_RP_FUDAO
        elif character == ROLE_PLAY_CHARACTER_LUOXIANG:
            conv_name = CONV_NAME_ZLM_RP_LUOXIANG
        elif character == ROLE_PLAY_CHARACTER_YAYA:
            conv_name = CONV_NAME_ZLM_RP_YAYA
        else:
            pass
    elif intent == INTENT_WRITING:
        pass
    elif intent == INTENT_CHAT:
        pass

    return get_conv_template(conv_name)

async def get_gen_params(
    intent: str,
    character: str,
    model_name: str,
    worker_addr: str,
    messages: Union[str, List[Dict[str, str]]],
    *,
    temperature: float,
    top_p: float,
    max_tokens: Optional[int],
    echo: Optional[bool],
    stream: Optional[bool],
    stop: Optional[Union[str, List[str]]],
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

    if isinstance(messages, str):
        prompt = messages
        raise ValueError(f"Invalid messages: type {messages}")
    else:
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

        # system role message must be the first one
        system_prompt = ""
        if messages[0]["role"] == "system":
            system_prompt = messages[0]["content"]

        # TODO get chracter from request
        # get character from last message
        if messages[-1]["role"] != "user":
            raise ValueError(f"Invalid messages: last message, {messages[-1]}")

        character = ""
        if intent == INTENT_ROLE_PLAY:
            if not messages[-1]["character"]:
                raise ValueError(f"Invalid messages: message character, {messages[-1]}")
            character = messages[-1]["character"]

            if character not in ROLE_PLAY_CHARACTERS:
                raise ValueError(f"Only {ROLE_PLAY_CHARACTERS} allowed now, your character {character}")

        # Hard cut-off long message: 优先保留最近的消息
        messages_reversed = []
        input_char_len = 0
        i=0
        for message in reversed(list(messages)):
            i = i + 1
            msg_id = message["id"]
            msg_role = message["role"]
            msg_intent = message["intent"]
            msg_content = message["content"]
            msg_character = message["character"]
            input_char_len += len(msg_content)

            if msg_id == "":
                # msg_id不可以为空
                raise ValueError(f"msg_id can't empty: {msg_id}")

            if intent == INTENT_ROLE_PLAY:
                # 角色扮演：只保留与当前角色一致的消息
                if msg_intent == INTENT_ROLE_PLAY and msg_character != character:
                    continue
            else:
                # 非角色扮演：丢弃所有角色扮演的消息
                if msg_intent == INTENT_ROLE_PLAY:
                    continue

            # 临时方案，当没有准确答案时，尽量以下面文本回复：【根据当前信息，无法准确理解，请提供额外信息。】
            if intent == INTENT_EXERCISE or intent == INTENT_QUESTION:
                if msg_role == "assistant" and re.search(r"(?:无法|不能).*?(?:给出|给定).*?(?:答案|回答)", msg_content) is not None:
                    logger.info(f"msg_id:{msg_id} change content")
                    msg_content = "根据当前信息，无法准确理解，请提供额外信息。"

            if (i + conv.offset) // 2 >= CONVERSATION_LEN_LIMIT:
                logger.info(f" Hard cut-off: hit CONVERSATION_LEN_LIMIT: {CONVERSATION_LEN_LIMIT}, len: {i}")
                if msg_role == "user":
                    # still keep the message if it's from user
                    messages_reversed.append([msg_id, conv.roles[0], msg_content])
                break

            if input_char_len >= INPUT_CHAR_LEN_LIMIT:
                logger.info(f"Hard cut-off: hit INPUT_CHAR_LEN_LIMIT: {INPUT_CHAR_LEN_LIMIT}, len: {input_char_len}")
                if msg_role == "user":
                    # still keep the message if it's from user
                    messages_reversed.append([msg_id, conv.roles[0], msg_content])
                break

            if msg_role == "user":
                messages_reversed.append([msg_id, conv.roles[0], msg_content])
            elif msg_role == "assistant":
                messages_reversed.append([msg_id, conv.roles[1], msg_content])
            elif msg_role == "system":
                continue
            else:
                raise ValueError(f"Unknown role: {msg_role}")

        if system_prompt is not None and len(system_prompt) > 0:
            conv.set_system_message(message["content"])

        for id, role, content in reversed(messages_reversed):
            #  = message
            conv.append_message(role, content)

        # Add a blank message for the assistant.
        conv.append_message(conv.roles[1], None)
        prompt = conv.get_prompt()

    log_prompt = prompt.replace("\n", "\\n")
    logger.info(f"intent: {intent}, character: {character}, conv: {conv.name}, model: {model_name}, prompt: {log_prompt}, input_char_len: {input_char_len}/{INPUT_CHAR_LEN_LIMIT}, messages:{messages_reversed}")

    if max_tokens is None:
        max_tokens = 512
    gen_params = {
        # "random_seed": random.randint(0, 1000),
        "model": model_name,
        "prompt": prompt,
        "temperature": temperature,
        "top_p": top_p,
        "max_new_tokens": max_tokens,
        "echo": echo,
        "stream": stream,
    }

    if not stop:
        gen_params.update(
            {"stop": conv.stop_str, "stop_token_ids": conv.stop_token_ids}
        )
    else:
        gen_params.update({"stop": stop})

    log_prompt = prompt.replace("\n", "\\n")
    logger.info(f"conv: {conv.name}, model: {model_name}, prompt: {log_prompt}")

    logger.debug(f"==== request ====\n{gen_params}")
    return gen_params


# async def get_gen_params_old(
#     intent: str,
#     character: str,
#     model_name: str,
#     worker_addr: str,
#     messages: Union[str, List[Dict[str, str]]],
#     *,
#     temperature: float,
#     top_p: float,
#     max_tokens: Optional[int],
#     echo: Optional[bool],
#     stream: Optional[bool],
#     stop: Optional[Union[str, List[str]]],
# ) -> Dict[str, Any]:
#     conv = await get_conv(model_name, worker_addr)
#     conv = Conversation(
#         name=conv["name"],
#         system_template=conv["system_template"],
#         system_message=conv["system_message"],
#         roles=conv["roles"],
#         messages=list(conv["messages"]),  # prevent in-place modification
#         offset=conv["offset"],
#         sep_style=SeparatorStyle(conv["sep_style"]),
#         sep=conv["sep"],
#         sep2=conv["sep2"],
#         stop_str=conv["stop_str"],
#         stop_token_ids=conv["stop_token_ids"],
#     )

#     if isinstance(messages, str):
#         prompt = messages
#         raise ValueError(f"Invalid messages: type {messages}")
#     else:
#         if len(messages) <= 0:
#             raise ValueError(f"Invalid messages: empty {messages}")

#         # system role message must be the first one
#         system_prompt = ""
#         if messages[0]["role"] == "system":
#             system_prompt = messages[0]["content"]

#         # TODO get chracter from request
#         # get character from last message
#         if messages[-1]["role"] != "user":
#             raise ValueError(f"Invalid messages: last message, {messages[-1]}")

#         character = ""
#         if intent == INTENT_ROLE_PLAY:
#             if not messages[-1]["character"]:
#                 raise ValueError(f"Invalid messages: message character, {messages[-1]}")
#             character = messages[-1]["character"]

#             if character not in ROLE_PLAY_CHARACTERS:
#                 raise ValueError(f"Only {ROLE_PLAY_CHARACTERS} allowed now, your character {character}")

#         conv = get_conversation_template(intent, character, model_name)

#         # Hard cut-off long message: 优先保留最近的消息
#         messages_reversed = []
#         input_char_len = 0
#         i=0
#         for message in reversed(list(messages)):
#             i = i + 1
#             msg_id = message["id"]
#             msg_role = message["role"]
#             msg_intent = message["intent"]
#             msg_content = message["content"]
#             msg_character = message["character"]
#             input_char_len += len(msg_content)

#             if msg_id == "":
#                 # msg_id不可以为空
#                 raise ValueError(f"msg_id can't empty: {msg_id}")

#             if intent == INTENT_ROLE_PLAY:
#                 # 角色扮演：只保留与当前角色一致的消息
#                 if msg_intent == INTENT_ROLE_PLAY and msg_character != character:
#                     continue
#             else:
#                 # 非角色扮演：丢弃所有角色扮演的消息
#                 if msg_intent == INTENT_ROLE_PLAY:
#                     continue

#             # 临时方案，当没有准确答案时，尽量以下面文本回复：【根据当前信息，无法准确理解，请提供额外信息。】
#             if intent == INTENT_EXERCISE or intent == INTENT_QUESTION:
#                 if msg_role == "assistant" and re.search(r"(?:无法|不能).*?(?:给出|给定).*?(?:答案|回答)", msg_content) is not None:
#                     logger.info(f"msg_id:{msg_id} change content")
#                     msg_content = "根据当前信息，无法准确理解，请提供额外信息。"

#             if (i + conv.offset) // 2 >= CONVERSATION_LEN_LIMIT:
#                 logger.info(f" Hard cut-off: hit CONVERSATION_LEN_LIMIT: {CONVERSATION_LEN_LIMIT}, len: {i}")
#                 if msg_role == "user":
#                     # still keep the message if it's from user
#                     messages_reversed.append([msg_id, conv.roles[0], msg_content])
#                 break

#             if input_char_len >= INPUT_CHAR_LEN_LIMIT:
#                 logger.info(f"Hard cut-off: hit INPUT_CHAR_LEN_LIMIT: {INPUT_CHAR_LEN_LIMIT}, len: {input_char_len}")
#                 if msg_role == "user":
#                     # still keep the message if it's from user
#                     messages_reversed.append([msg_id, conv.roles[0], msg_content])
#                 break

#             if msg_role == "user":
#                 messages_reversed.append([msg_id, conv.roles[0], msg_content])
#             elif msg_role == "assistant":
#                 messages_reversed.append([msg_id, conv.roles[1], msg_content])
#             elif msg_role == "system":
#                 continue
#             else:
#                 raise ValueError(f"Unknown role: {msg_role}")

#         if system_prompt is not None and len(system_prompt) > 0:
#             conv.set_system_message(message["content"])

#         for id, role, content in reversed(messages_reversed):
#             #  = message
#             conv.append_message(role, content)

#         # Add a blank message for the assistant.
#         conv.append_message(conv.roles[1], None)

#         is_chatglm = "chatglm" in model_name.lower()
#         if is_chatglm:
#             prompt = conv.messages[conv.offset :]
#         else:
#             prompt = conv.get_prompt()

#     log_prompt = prompt.replace("\n", "\\n")
#     logger.info(f"intent: {intent}, character: {character}, conv: {conv.name}, model: {model_name}, prompt: {log_prompt}, messages:{messages_reversed}")

#     if max_tokens is None:
#         max_tokens = 512

#     gen_params = {
#         "model": model_name,
#         "prompt": prompt,
#         "temperature": temperature,
#         "top_p": top_p,
#         "max_new_tokens": max_tokens,
#         "echo": echo,
#         "stream": stream,
#     }

#     if stop is None:
#         gen_params.update(
#             {"stop": conv.stop_str, "stop_token_ids": conv.stop_token_ids}
#         )
#     else:
#         gen_params.update({"stop": stop})

#     logger.debug(f"==== request ====\n{gen_params}")
#     return gen_params


async def chat_completion_stream_generator(
    model_name: str, gen_params: Dict[str, Any], n: int, worker_addr: str, request
) -> Generator[str, Any, None]:
    """
    Event stream format:
    https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events#event_stream_format
    """
    id = f"chatcmpl-{shortuuid.random()}"
    finish_stream_events = []
    for i in range(n):
        first_cost = 0
        total_cost = 0
        output_prompt = ""
        prompt_tokens = 0
        output_completion_tokens = 0
        output_total_tokens = 0

        previous_text = ""
        output_completion = ""
        has_default_message_send = False
        async for content in generate_completion_stream(gen_params, worker_addr):
            if content["error_code"] != 0:
                yield f"data: {json.dumps(content, ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"
                return

            if not has_default_message_send:
                # First chunk with role
                choice_data = ChatCompletionResponseStreamChoice(
                    index=i,
                    delta=DeltaMessage(role="assistant"),
                    finish_reason=None,
                )
                chunk = ChatCompletionStreamResponse(
                    id=id, choices=[choice_data], model=model_name, usage=UsageInfo()
                )
                yield f"data: {json.dumps(chunk.model_dump(exclude_unset=True), ensure_ascii=False)}\n\n"
                has_default_message_send = True

            decoded_unicode = content["text"].replace("\ufffd", "")
            delta_text = decoded_unicode[len(previous_text) :]
            previous_text = decoded_unicode

            if len(delta_text) == 0:
                delta_text = None
            choice_data = ChatCompletionResponseStreamChoice(
                index=i,
                delta=DeltaMessage(content=delta_text),
                finish_reason=content.get("finish_reason", None),
            )
            first_cost = content["usage"].get("first_cost")
            total_cost = content["usage"].get("cost")
            prompt_tokens = content["usage"].get("prompt_tokens")
            output_completion_tokens = content["usage"].get("completion_tokens")
            output_total_tokens = content["usage"].get("total_tokens")

            chunk = ChatCompletionStreamResponse(
                id=id, choices=[choice_data], model=model_name,
                usage = UsageInfo(
                    prompt_tokens=prompt_tokens,
                    completion_tokens=output_completion_tokens,
                    total_tokens=output_total_tokens
                ),
            )

            # output_prompt = content["text"]

            # if first_cost == 0 or first_cost > cost:
            #     first_cost = cost
            # if total_cost == 0 or total_cost < cost:
            #     total_cost = cost
            # if output_completion_tokens == 0 or output_completion_tokens < completion_tokens:
            #     output_completion_tokens = completion_tokens
            # if output_total_tokens == 0 or output_total_tokens < total_tokens:
            #     output_total_tokens = total_tokens
            if delta_text != None:
                output_completion = output_completion + delta_text

            if delta_text is None:
                if content.get("finish_reason", None) is not None:
                    finish_stream_events.append(chunk)
                continue
            yield f"data: {json.dumps(chunk.model_dump(exclude_unset=True), ensure_ascii=False)}\n\n"

        uda_data = json.dumps({
            "first_cost": first_cost,
            "total_cost": total_cost,
            "request": request.dict(),
            "input_prompt": gen_params["prompt"],
            "output_completion": output_completion,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": output_completion_tokens,
            "total_tokens": output_total_tokens,
        })

        logger.info(uda_data, extra={'uda': True})
    # There is not "content" field in the last delta message, so exclude_none to exclude field "content".
    for finish_chunk in finish_stream_events:
        yield f"data: {json.dumps(finish_chunk.model_dump(exclude_unset=True), ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


async def generate_completion_stream(payload: Dict[str, Any], worker_addr: str):
    controller_address = app_settings.controller_address
    async with AsyncClientWithRequestId() as client:
        delimiter = b"\0"
        async with client.stream(
            "POST",
            worker_addr + "/worker_generate_stream",
            headers=headers,
            json=payload,
            timeout=WORKER_API_TIMEOUT,
        ) as response:
            # content = await response.aread()

            content_type = response.headers.get('content-type')
            logging.debug(f"worker_generate_stream response, content type: {content_type}")
            if content_type and str.lower(content_type) == 'application/x-ndjson':
                async for chunk in response.aiter_lines():
                    if not chunk:
                        continue
                    data = json.loads(chunk)
                    yield data
            else:
                async for raw_chunk in response.aiter_raw():
                    for chunk in raw_chunk.split(delimiter):
                        if not chunk:
                            continue
                        data = json.loads(chunk.decode())
                        yield data


# async def chat_completion(model_name: str, gen_params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
#     async with httpx.AsyncClient() as client:
#         if app_settings.worker_address == "":
#             worker_addr = await _get_worker_address(ctx, model_name, client)
#         else:
#             worker_addr = app_settings.worker_address

#         output = None
#         delimiter = b"\0"
#         headers["x_bd_logid"] = ctx.log_id
#         headers["x-request-id"] = ctx.request_id
#         headers["tracecode"] = ctx.trace_code
#         async with client.stream(
#             "POST",
#             worker_addr + "/worker_generate_stream",
#             headers=headers,
#             json=gen_params,
#             timeout=WORKER_API_TIMEOUT,
#         ) as response:
#             if response.status_code == 429:
#                 raise HTTPException(status_code=429, detail="429 Too Many Requests")
#             content = await response.aread()

#         first_cost = 0
#         for chunk in content.split(delimiter):
#             if not chunk:
#                 continue
#             data = json.loads(chunk.decode())
#             cost = data["usage"].get("cost")
#             if first_cost == 0 or first_cost > cost:
#                 first_cost = cost
#             data["usage"]["first_cost"] = first_cost
#             output = data

#         return output


@app.post("/v1/chat/stream")
async def create_chat_completion_stream(request: ChatStreamRequest):
# async def create_chat_completion_stream(ctx, body):
    """Creates a completion for the chat message"""
    # TODO implements the system setting intialize here
    # request.stream = True
    # request.stop = "</s>"
    # request = ChatStreamRequest(**body)
    logger.debug(f"request:{request}")
    if request.model is None:
        request.model = app_settings.model_name

    # check intent
    intent = request.intent
    error_check_ret = await check_intent(intent)
    if error_check_ret is not None:
        return error_check_ret

    error_check_ret = await check_model(request)
    if error_check_ret is not None:
        return error_check_ret

    error_check_ret = check_requests(request)
    if error_check_ret is not None:
        return error_check_ret

    async with AsyncClientWithRequestId() as client:
        model_name = request.model.split('/')[0]
        worker_addr = await _get_worker_address(model_name, client)

        try:
            gen_params = await get_gen_params(
                request.intent,
                request.character,
                request.model,
                worker_addr,
                request.messages,
                temperature=request.temperature,
                top_p=request.top_p,
                max_tokens=request.max_tokens,
                echo=False,
                stream=request.stream,
                stop=request.stop,
            )
        except Exception as e:
            return create_error_response(ErrorCode.PARAM_OUT_OF_RANGE, str(e))
        error_check_ret = await check_length(
            request,
            gen_params["prompt"],
            gen_params["max_new_tokens"],
            worker_addr,
            client,
        )
        if error_check_ret is not None:
            logger.warn(f"invalid length, {error_check_ret.body}")
            return error_check_ret


        # RESPONSE: Stream = true
        if request.stream:
            generator = chat_completion_stream_generator(
                request.model, gen_params, request.n, worker_addr, request
            )
            return StreamingResponse(generator, media_type="text/event-stream")


    #     # RESPONSE: Stream = false
    #     choices = []
    #     # TODO: batch the requests. maybe not necessary if using CacheFlow worker
    #     chat_completions = []
    #     for i in range(request.n):
    #         content = asyncio.create_task(generate_completion(gen_params, worker_addr))
    #         chat_completions.append(content)
    #     try:
    #         all_tasks = await asyncio.gather(*chat_completions)
    #     except Exception as e:
    #         logger.warn(f"internal error, {str(e)}")
    #         return create_error_response(ErrorCode.INTERNAL_ERROR, str(e))
    #     usage = UsageInfo()
    #     for i, content in enumerate(all_tasks):
    #         if content["error_code"] != 0:
    #             return create_error_response(content["error_code"], content["text"])
    #         choices.append(
    #             ChatCompletionResponseChoice(
    #                 index=i,
    #                 message=ChatMessage(role="assistant", content=content["text"]),
    #                 finish_reason=content.get("finish_reason", "stop"),
    #             )
    #         )

    #         if "usage" in content:
    #             task_usage = UsageInfo.parse_obj(content["usage"])
    #             for usage_key, usage_value in task_usage.dict().items():
    #                 setattr(usage, usage_key, getattr(usage, usage_key) + usage_value)

    #         first_cost = content["usage"].get("first_cost")
    #         total_cost = content["usage"].get("cost")
    #         prompt_tokens = content["usage"].get("prompt_tokens")
    #         output_completion_tokens = content["usage"].get("completion_tokens")
    #         output_total_tokens = content["usage"].get("total_tokens")
    #         output_prompt = content["text"]

    #         uda_data = json.dumps({
    #             "first_cost": first_cost,
    #             "total_cost": total_cost,
    #             "request": request.dict(),
    #             "input_prompt": gen_params["prompt"],
    #             "output_completion": output_prompt,
    #             "prompt_tokens": prompt_tokens,
    #             "completion_tokens": output_completion_tokens,
    #             "total_tokens": output_total_tokens,
    #         })
    #         logger.info(uda_data, extra={'uda': True})

    # return ChatCompletionResponse(model=request.model, choices=choices, usage=usage)


# @app.get("/ready")
# def ready():
#     return "succ"
    # if app_settings.worker_address == "":
    #         controller_address = app_settings.controller_address
    #         ret = requests.post(
    #             controller_address + "/get_worker_address", json={"model": app_settings.model_name}
    #         )
    #         worker_addr = ret.json()["address"]
    #         # No available worker
    #         if worker_addr == "":
    #             raise ValueError(f"No available worker for {app_settings.model_name}")
    # else:
    #     worker_addr = app_settings.worker_address
    #
    # # print(f"worker_addr:{worker_addr}")
    # if worker_addr == "":
    #     raise ValueError(f"No available workers for {app_settings.model_name}")
    #
    # if args.is_triton_worker:
    #     # todo triton worker ready
    #     try:
    #         response = requests.get(worker_addr+"/ready")
    #         flag = '"succ"'
    #         if response.status_code == 200 and response.text == flag:
    #             return "succ"
    #     except requests.exceptions.RequestException as e:
    #         return "fail"
    #     return "fail"
    # else:
    #     conv = get_conversation_template(INTENT_CHAT, "", app_settings.model_name)
    #     conv.append_message(conv.roles[0], "Tell me a story with 10 words.")
    #     conv.append_message(conv.roles[1], None)
    #     prompt = conv.get_prompt()
    #
    #     gen_params = {
    #         "model": app_settings.model_name,
    #         "prompt": prompt,
    #         "temperature": 0.0,
    #         "max_new_tokens": 6,
    #         "stop": conv.stop_str,
    #         "stop_token_ids": conv.stop_token_ids,
    #         "echo": False,
    #         "stream": False,
    #     }
    #     try:
    #         response = requests.post(
    #             worker_addr + "/worker_generate_completion",
    #             json=gen_params,
    #             timeout=15,
    #         )
    #         response = response.json()
    #     except requests.exceptions.RequestException as e:
    #         raise ValueError(f"worker_generate_completion fail, model:{app_settings.model_name}")
    #     # print(response)
    #     if response['error_code'] != 0:
    #         return "fail"
    #     # print(f"output:{response['text']}")
    #     return "succ"



INTENT_CHAT = "chat"
INTENT_ROLE_PLAY = "role_play"
INTENT_WRITING = "writing"
INTENT_EXERCISE = "exercise"
INTENT_QUESTION = "question"
VALID_INTENT_VALUES = [
    INTENT_CHAT,
    INTENT_ROLE_PLAY,
    INTENT_WRITING,
    INTENT_EXERCISE,
    INTENT_QUESTION,
]

ROLE_PLAY_CHARACTER_LUOXIANG = "luoxiang"
ROLE_PLAY_CHARACTER_YAYA = "yaya"
ROLE_PLAY_CHARACTER_FUDAO = "fudao"
ROLE_PLAY_CHARACTERS = [
    ROLE_PLAY_CHARACTER_LUOXIANG,
    ROLE_PLAY_CHARACTER_YAYA,
    ROLE_PLAY_CHARACTER_FUDAO,
]


async def check_intent(intent) -> Optional[JSONResponse]:
    ret = None

    if intent is None or intent not in VALID_INTENT_VALUES:
        ret = create_error_response(
            ErrorCode.INVALID_INTENT,
            f"Only {VALID_INTENT_VALUES} allowed now, your intent {intent}",
        )
    return ret


# if __name__ == "__main__":
#     parser = argparse.ArgumentParser(description="ZLM Chatbot API server.")
#     parser.add_argument("--host", type=str, default="0.0.0.0", help="host name")
#     parser.add_argument("--port", type=int, default=80, help="port number")
#     parser.add_argument(
#         "--controller-address", type=str, default="http://localhost:21001"
#     )
#     parser.add_argument(
#         "--worker-address", type=str, default="", help="model worker address, like http://localhost:31001"
#     )
#     parser.add_argument(
#         "--is-triton-worker", action="store_true", help="is or not triton worker,default: False(not worker)"
#     )
#     parser.add_argument("--model-name", type=str, help="default model name")
#     parser.add_argument(
#         "--allow-credentials", action="store_true", help="allow credentials"
#     )
#     parser.add_argument(
#         "--allowed-origins", type=json.loads, default=["*"], help="allowed origins"
#     )
#     parser.add_argument(
#         "--allowed-methods", type=json.loads, default=["*"], help="allowed methods"
#     )
#     parser.add_argument(
#         "--allowed-headers", type=json.loads, default=["*"], help="allowed headers"
#     )
#     args = parser.parse_args()

#     app.add_middleware(
#         CORSMiddleware,
#         allow_origins=args.allowed_origins,
#         allow_credentials=args.allow_credentials,
#         allow_methods=args.allowed_methods,
#         allow_headers=args.allowed_headers,
#     )
#     app_settings.controller_address = args.controller_address
#     app_settings.worker_address = args.worker_address
#     app_settings.model_name = args.model_name
#     if app_settings.worker_address != "" and app_settings.model_name == None:
#         app_settings.model_name = "zlm"

#     logger = build_logger("zlm_chatbot", f"./logs/zlm_chatbot_server.log")

#     logger.info(f"args: {args}")

#     uvicorn.run(app, host=args.host, port=args.port, log_level="info")
