import argparse
import json
import logging
import random
import time
from typing import Iterator, Optional
import pytest
import requests
import config
from test_build_request_common import (
    gen_chat_prompt, gen_text_prompt, prompts, zrole_prompts, gen_chat_prompt_zrole, gen_chat_prompt_crushie,
    gen_tools_prompt
)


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
    else:
        return line.decode("utf-8")  # for non-stream mode


def parse_stream(rbody: Iterator[bytes]) -> Iterator[str]:
    _line = parse_stream_helper(line)
    if _line is not None:
        yield _line


def main_func(
    server, server_type, api_type, stream, model_name, duration='2s', request_id=None, finish_reason='stop', n=1, enable_thinking=False, stream_options=None, min_tokens=None
):
    model = model_name
    if server_type == "zlm":
        prompt = random.choice(prompts[duration])
    elif server_type == "zrole":
        prompt = random.choice(zrole_prompts[duration])
    elif server_type == "crushie":
        prompt = random.choice(zrole_prompts[duration])
    elif server_type == "pooca":
        prompt = random.choice(zrole_prompts[duration])
    else:
        raise ValueError(f"invalid server_type value, {server_type}")

    if api_type == "chat":
        url = f"{server}/openai/v1/chat/completions?id={request_id}"
        if server_type == "zlm":
            if finish_reason == 'stop':
                payload = gen_chat_prompt(model=model, content=prompt, stream=stream, n=n, enable_thinking=enable_thinking, stream_options=stream_options, min_tokens=min_tokens)
            elif finish_reason == 'length':
                payload = gen_chat_prompt(model=model, content=prompt, max_tokens=2, stream=stream, n=n, enable_thinking=enable_thinking, stream_options=stream_options, min_tokens=min_tokens)
        elif server_type == "zrole":
            if finish_reason == 'stop':
                payload = gen_chat_prompt_zrole(model=model, content=prompt, stream=stream, n=n, enable_thinking=enable_thinking, stream_options=stream_options, min_tokens=min_tokens)
            elif finish_reason == 'length':
                payload = gen_chat_prompt_zrole(model=model, content=prompt, max_tokens=2, stream=stream, n=n, enable_thinking=enable_thinking, stream_options=stream_options, min_tokens=min_tokens)
        elif server_type == "crushie":
            if finish_reason == 'stop':
                payload = gen_chat_prompt_crushie(model=model, content=prompt, stream=stream, n=n, enable_thinking=enable_thinking, stream_options=stream_options, min_tokens=min_tokens)
            elif finish_reason == 'length':
                payload = gen_chat_prompt_crushie(model=model, content=prompt, max_tokens=2, stream=stream, n=n, enable_thinking=enable_thinking, stream_options=stream_options, min_tokens=min_tokens)
        elif server_type == "pooca":
            if finish_reason == 'stop':
                payload = gen_chat_prompt_zrole(model=model, content=prompt, stream=stream, n=n, enable_thinking=enable_thinking, stream_options=stream_options, min_tokens=min_tokens)
            elif finish_reason == 'length':
                payload = gen_chat_prompt_zrole(model=model, content=prompt, max_tokens=2, stream=stream, n=n, enable_thinking=enable_thinking, stream_options=stream_options, min_tokens=min_tokens)
    elif api_type == "text":
        url = f"{server}/openai/v1/completions?id={request_id}"
        if finish_reason == 'stop':
            payload = gen_text_prompt(model=model, content=prompt, stream=stream, min_tokens=min_tokens)
        elif finish_reason == 'length':
            payload = gen_text_prompt(model=model, content=prompt, max_tokens=2, stream=stream, min_tokens=min_tokens)
    else:
        raise ValueError(f"invalid api_type value, {api_type}")

    #usage检测，不前置直接赋值stream_options传入api，用于检测api内部默认值是否符合预期
    if stream_options is None:
        include_usage = True if server_type == 'zlm' else False
        continuous_usage_stats = True if server_type == 'zlm' else False
    else:
        include_usage = stream_options.get("include_usage", True) # api内部默认值为True
        continuous_usage_stats = stream_options.get("continuous_usage_stats", False)

    logging.info(f"url: {url}, payload: {payload}")

    try:
        with requests.post(url, json=payload, stream=True, timeout=20) as response:
            assert response.status_code == 200
            content = ""
            contents = ["" for i in range(n)] # stream and chat request for checkout n content
            reasoning_contents = ["" for i in range(n)] # stream and chat request for checkout n reasoning content
            contents_finished_num = 0 # stream and chat request for check finished num
            contents_role_num = 0 # stream and chat request for check role num
            had_finished = False
            for line in response.iter_lines():
                chunk = parse_stream_helper(line=line)
                if not chunk:
                    continue
                if stream:
                    try:
                        if api_type == "chat":
                            chunk = json.loads(chunk)
                            if len(chunk["choices"]) != 0 and chunk["choices"][0]["delta"].get("role"):
                                contents_role_num += 1
                                continue # skip role message

                            # usage检查
                            if not include_usage:
                                assert not chunk.get("usage", None)
                            else:
                                if continuous_usage_stats:
                                    assert chunk["usage"]
                                if not continuous_usage_stats and had_finished:
                                    # 这种情况会在返回DONE前返回一个choices为空但usage不为空的chunk
                                    assert not chunk["choices"] # 空list
                                    assert chunk["usage"]
                                    continue

                            if stream and chunk["choices"][0]["finish_reason"] is not None:
                                assert len(chunk["choices"][0]["delta"]) == 0
                                if finish_reason == 'stop':
                                    contents_finished_num += 1
                                    assert chunk["choices"][0]["finish_reason"] in ["stop", "length"]
                                elif finish_reason == 'length':
                                    contents_finished_num += 1
                                    assert chunk["choices"][0]["finish_reason"] == "length"
                                had_finished = contents_finished_num == n
                                continue
                            else:
                                contents[int(chunk["choices"][0]["index"])] += chunk["choices"][0]["delta"]["content"] \
                                    if chunk["choices"][0]["delta"]["content"] else ""
                                reasoning_contents[int(chunk["choices"][0]["index"])] += \
                                    chunk["choices"][0]["delta"].get("reasoning_content", "") if chunk["choices"][0]["delta"].get("reasoning_content", "") is not None else ""
                                if chunk["choices"][0]["delta"]["content"] is None and chunk["choices"][0]["delta"].get("reasoning_content", "") is None:
                                    chunk = None
                                else:
                                    chunk = chunk["choices"][0]["delta"].get("reasoning_content", "") if chunk["choices"][0]["delta"].get("reasoning_content", "") else "" + \
                                        chunk["choices"][0]["delta"]["content"] if chunk["choices"][0]["delta"]["content"] else ""
                        else:
                            chunk = json.loads(chunk)["choices"][0]["text"]
                        content += chunk
                    except Exception as exc:
                        logging.error(
                            f"(id: {request_id}, {duration}) json decode failed, error: {str(exc)}, content: {chunk}"
                        )
                        assert 0
                else:
                    content += chunk

            content = content.replace("\n", "\\n")
            if stream and api_type == 'chat':
                for i in range(n):
                    contents[i] = contents[i].replace("\n", "\\n")
                    reasoning_contents[i] = reasoning_contents[i].replace("\n", "\\n")
            if stream:
                if api_type == 'chat':
                    assert contents_role_num == n
                    assert contents_finished_num == n
                    # 从配置读取 thinking tokens
                    thinking_start_token = config.THINKING_START_TOKEN
                    thinking_end_token = config.THINKING_END_TOKEN
                    for content in contents:
                        assert len(content.strip()) != 0
                        if enable_thinking: ## 检测不会含有类似<thi的前缀和</thi的后缀
                            for idx in range(1, len(thinking_start_token)):
                                assert not content.startswith(thinking_start_token[:idx])
                                assert not content.endswith(thinking_end_token[:idx])
                    if enable_thinking:
                        for content in reasoning_contents:
                            assert len(content.strip()) != 0
                            for idx in range(1, len(thinking_end_token)): ## 检测不会含有类似<thi的前缀和</thi的后缀
                                assert not content.endswith(thinking_end_token[:idx])
                                assert not content.startswith(thinking_start_token[:idx])
                else:
                    assert len(content.strip()) != 0
            else:
                content_js = json.loads(content)
                assert len(content_js["choices"]) != 0
                if finish_reason == 'stop':
                    if api_type == "chat":
                        assert len(content_js["choices"][0]["message"]["content"]) > 0
                    if api_type == "text":
                        assert len(content_js["choices"][0]["text"]) > 0
                    assert content_js['choices'][0]['finish_reason'] in ['stop', 'length']
                elif finish_reason == 'length':
                    assert content_js['choices'][0]['finish_reason'] == 'length'
            logging.info(f"result: {content}\n")

    except Exception as exc:
        logging.error(f"error: {exc}")
        assert 0


def test_zlm_chat_stream_2s():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '2s', None)

def test_zlm_chat_nonstream_2s():
    main_func(config.SERVER, 'zlm', 'chat', False, config.get_zlm_model_name(), '2s', None)

def test_zlm_chat_stream_2s_thinking():
    if not config.REASON_MODE:
        pytest.skip()
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '2s', None, enable_thinking=True)

def test_zlm_chat_stream_2s_n3():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '2s', n=3)

def test_zlm_chat_nonstream_2s_n3():
    main_func(config.SERVER, 'zlm', 'chat', False, config.get_zlm_model_name(), '2s', n=3)

def test_zlm_chat_stream_2s_n3_thinking():
    if not config.REASON_MODE:
        pytest.skip()
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '2s', n=3, enable_thinking=True)

def test_zlm_text_stream_2s():
    main_func(config.SERVER, 'zlm', 'text', True, config.get_zlm_model_name(), '2s', None)

def test_zlm_text_nonstream_2s():
    main_func(config.SERVER, 'zlm', 'text', False, config.get_zlm_model_name(), '2s', None)

def test_zrole_chat_stream_2s():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '2s', None)

def test_zrole_chat_nonstream_2s():
    main_func(config.SERVER, 'zrole', 'chat', False, 'zroleplay', '2s', None)

def test_zrole_chat_stream_2s_n3():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '2s', n=3)

def test_zrole_chat_nonstream_2s_n3():
    main_func(config.SERVER, 'zrole', 'chat', False, 'zroleplay', '2s', n=3)

def test_zlm_chat_stream_5s():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '5s', None)

def test_zlm_chat_nonstream_5s():
    main_func(config.SERVER, 'zlm', 'chat', False, config.get_zlm_model_name(), '5s', None)

def test_zlm_chat_stream_5s_thinking():
    if not config.REASON_MODE:
        pytest.skip()
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '5s', None, enable_thinking=True)

def test_zlm_chat_stream_5s_n3():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '5s', n=3)

def test_zlm_chat_nonstream_5s_n3():
    main_func(config.SERVER, 'zlm', 'chat', False, config.get_zlm_model_name(), '5s', n=3)

def test_zlm_text_stream_5s():
    main_func(config.SERVER, 'zlm', 'text', True, config.get_zlm_model_name(), '5s', None)

def test_zlm_text_nonstream_5s():
    main_func(config.SERVER, 'zlm', 'text', False, config.get_zlm_model_name(), '5s', None)

def test_zrole_chat_stream_5s():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '5s', None)

def test_zrole_chat_nonstream_5s():
    main_func(config.SERVER, 'zrole', 'chat', False, 'zroleplay', '5s', None)

def test_zrole_chat_stream_5s_n3():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '5s', n=3)

def test_zrole_chat_nonstream_5s_n3():
    main_func(config.SERVER, 'zrole', 'chat', False, 'zroleplay', '5s', n=3)

def test_zlm_chat_stream_10s():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '10s', None)

def test_zlm_chat_nonstream_10s():
    main_func(config.SERVER, 'zlm', 'chat', False, config.get_zlm_model_name(), '10s', None)

def test_zlm_chat_stream_10s_thinking():
    if not config.REASON_MODE:
        pytest.skip()
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '10s', None, enable_thinking=True)

def test_zlm_chat_stream_10s_n3():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '10s', n=3)

def test_zlm_chat_nonstream_10s_n3():
    main_func(config.SERVER, 'zlm', 'chat', False, config.get_zlm_model_name(), '10s', n=3)

def test_zlm_text_stream_10s():
    main_func(config.SERVER, 'zlm', 'text', True, config.get_zlm_model_name(), '10s', None)

def test_zlm_text_nonstream_10s():
    main_func(config.SERVER, 'zlm', 'text', False, config.get_zlm_model_name(), '10s', None)

def test_zrole_chat_stream_10s():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '10s', None)

def test_zrole_chat_nonstream_10s():
    main_func(config.SERVER, 'zrole', 'chat', False, 'zroleplay', '10s', None)

def test_zrole_chat_stream_10s_n3():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '10s', n=3)

def test_zrole_chat_nonstream_10s_n3():
    main_func(config.SERVER, 'zrole', 'chat', False, 'zroleplay', '10s', n=3)

def test_zlm_chat_stream_5s_stop_by_length():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '5s', None, 'length')

def test_zlm_chat_nonstream_5s_stop_by_length():
    main_func(config.SERVER, 'zlm', 'chat', False, config.get_zlm_model_name(), '5s', None, 'length')

def test_zlm_chat_stream_5s_stop_by_length_n3():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '5s', None, 'length', n=3)

def test_zlm_chat_nonstream_5s_stop_by_length():
    main_func(config.SERVER, 'zlm', 'chat', False, config.get_zlm_model_name(), '5s', None, 'length', n=3)

def test_zlm_text_stream_5s_stop_by_length():
    main_func(config.SERVER, 'zlm', 'text', True, config.get_zlm_model_name(), '5s', None, 'length')

def test_zlm_text_nonstream_5s_stop_by_length():
    main_func(config.SERVER, 'zlm', 'text', False, config.get_zlm_model_name(), '5s', None, 'length')

def test_zrole_chat_stream_5s_stop_by_length():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '5s', None, 'length')

def test_zrole_chat_nonstream_5s_stop_by_length():
    main_func(config.SERVER, 'zrole', 'chat', False, 'zroleplay', '5s', None, 'length')

def test_zrole_chat_stream_5s_stop_by_length_n3():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '5s', None, 'length', n=3)

def test_zrole_chat_nonstream_5s_stop_by_length_n3():
    main_func(config.SERVER, 'zrole', 'chat', False, 'zroleplay', '5s', None, 'length', n=3)

def test_zrole_chat_stream_continous_usage():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '2s', None, stream_options={"include_usage": True, "continuous_usage_stats": True})

def test_zrole_chat_stream_none_continous_usage():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '2s', None, stream_options={"include_usage": True, "continuous_usage_stats": False})

def test_zrole_chat_stream_none_continous_usage_n3():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '2s', None, stream_options={"include_usage": True, "continuous_usage_stats": False}, n=3)

def test_zrole_chat_stream_none_usage():
    main_func(config.SERVER, 'zrole', 'chat', True, 'zroleplay', '2s', None, stream_options={"include_usage": False, "continuous_usage_stats": False})

def test_zlm_chat_stream_continous_usage():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '2s', stream_options={"include_usage": True, "continuous_usage_stats": True})

def test_zlm_chat_stream_none_continous_usage():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '2s', stream_options={"include_usage": True, "continuous_usage_stats": False})

def test_zlm_chat_stream_none_usage():
    main_func(config.SERVER, 'zlm', 'chat', True, config.get_zlm_model_name(), '2s', stream_options={"include_usage": False, "continuous_usage_stats": False})

# API 中增加对应模型支持
# worker_address_by_group_pct:
#     "crushie":
#         - pct: 100
#             worker: http://10.32.154.155:8099
#     "crushie-summary":
#         - pct: 100
#             worker: http://10.110.233.151:8099
# crushie - 需要配置 crushie 后端模型支持
def test_crushie_chat_stream_2s():
    main_func(
        server=config.SERVER, server_type='crushie', api_type='chat', stream=True, model_name='crushie', duration='5s', stream_options={"include_usage": True, "continuous_usage_stats": False}
    )
# crushie-summary - 需要配置 crushie 后端模型支持
def test_crushie_summary_chat_stream_2s():
    main_func(
        server=config.SERVER, server_type='crushie', api_type='chat', stream=True, model_name='crushie-summary', duration='5s', stream_options={"include_usage": True, "continuous_usage_stats": False}
    )

# API 中增加对应模型支持
# worker_address_by_group_pct:
#     "pooca":
#         - pct: 100
#             worker: http://10.32.154.155:8099
#     "pooca-summary":
#         - pct: 100
#             worker: http://10.110.233.151:8099
#     "pooca-route":
#         - pct: 100
#             worker: http://10.110.233.151:8099
# pooca - 需要配置 pooca 后端模型支持
def test_pooca_chat_stream_2s():
    main_func(
        server=config.SERVER, server_type='pooca', api_type='chat', stream=True, model_name='pooca', duration='5s', stream_options={"include_usage": True, "continuous_usage_stats": False}
    )
# pooca-summary - 需要配置 pooca 后端模型支持
def test_pooca_summary_chat_stream_2s():
    main_func(
        server=config.SERVER, server_type='pooca', api_type='chat', stream=True, model_name='pooca-summary', duration='5s', stream_options={"include_usage": True, "continuous_usage_stats": False}
    )
# pooca-route - 需要配置 pooca 后端模型支持
def test_pooca_route_chat_stream_2s():
    main_func(
        server=config.SERVER, server_type='pooca', api_type='chat', stream=True, model_name='pooca-route', duration='5s', stream_options={"include_usage": True, "continuous_usage_stats": False}
    )


# zlm-vl- 模型名会触发 API 直接请求 worker 的 /v1/chat/completions 接口
def test_zlm_vl_chat_stream_2s():
    main_func(
        server=config.SERVER, server_type='zlm', api_type='chat', stream=True, model_name='zlm-vl-v3.0.3-fp8', duration='2s', stream_options={"include_usage": True, "continuous_usage_stats": False}
    )

# zlm-vl- 模型名会触发 API 直接请求 worker 的 /v1/chat/completions 接口
def test_zlm_vl_text_stream_2s():
    main_func(
        server=config.SERVER, server_type='zlm',  api_type='text', stream=True, model_name='zlm-vl-v3.0.3-fp8', duration='2s', stream_options={"include_usage": True, "continuous_usage_stats": False}
    )

# 验证 min_tokens 参数 - zrole
def test_zrole_chat_stream_min_tokens_50():
    main_func(
        server=config.SERVER, server_type='zrole', api_type='chat', stream=True, model_name='zroleplay', duration='2s', min_tokens=50
    )

def test_zrole_chat_nostream_min_tokens_50():
    main_func(
        server=config.SERVER, server_type='zrole', api_type='chat', stream=False, model_name='zroleplay', duration='2s', min_tokens=50
    )

def test_zrole_text_stream_min_tokens_50():
    main_func(
        server=config.SERVER, server_type='zrole', api_type='text', stream=True, model_name='zroleplay', duration='2s', min_tokens=50
    )

def test_zrole_text_nostream_min_tokens_50():
    main_func(
        server=config.SERVER, server_type='zrole', api_type='text', stream=False, model_name='zroleplay', duration='2s', min_tokens=50
    )

# 验证 min_tokens 参数 - zlm
def test_zlm_chat_stream_min_tokens_50():
    main_func(
        server=config.SERVER, server_type='zlm', api_type='chat', stream=True, model_name=config.get_zlm_model_name(), duration='2s', min_tokens=50
    )

def test_zlm_chat_nostream_min_tokens_50():
    main_func(
        server=config.SERVER, server_type='zlm', api_type='chat', stream=False, model_name=config.get_zlm_model_name(), duration='2s', min_tokens=50
    )

def test_zlm_text_stream_min_tokens_50():
    main_func(
        server=config.SERVER, server_type='zlm', api_type='text', stream=True, model_name=config.get_zlm_model_name(), duration='2s', min_tokens=50
    )

def test_zlm_text_nostream_min_tokens_50():
    main_func(
        server=config.SERVER, server_type='zlm', api_type='text', stream=False, model_name=config.get_zlm_model_name(), duration='2s', min_tokens=50
    )


def validate_tool_calls(tool_calls_found, available_tools=None):
    """
    Validate the structure and content of tool calls

    Args:
        tool_calls_found: List of tool call objects to validate
        available_tools: List of available tool definitions to check against

    Raises:
        AssertionError: If any validation fails
    """
    if not tool_calls_found:
        return  # Empty list is valid

    # Get available function names from provided tools
    available_functions = set()
    if available_tools:
        available_functions = {tool["function"]["name"] for tool in available_tools}

    for i, tool_call in enumerate(tool_calls_found):
        # Validate tool call structure
        assert isinstance(tool_call, dict), f"Tool call {i} should be a dict, got {type(tool_call)}"
        assert "id" in tool_call, f"Tool call {i} missing 'id' field"
        assert "type" in tool_call, f"Tool call {i} missing 'type' field"
        assert "function" in tool_call, f"Tool call {i} missing 'function' field"

        # Validate type field
        assert tool_call["type"] == "function", f"Tool call {i} type should be 'function', got {tool_call['type']}"

        # Validate function structure
        function_data = tool_call["function"]
        assert isinstance(function_data, dict), f"Tool call {i} function should be a dict, got {type(function_data)}"
        assert "name" in function_data, f"Tool call {i} function missing 'name' field"

        function_name = function_data["name"]

        # Validate function name is in available tools
        if available_functions:
            assert function_name in available_functions, f"Tool call {i} function '{function_name}' not in available tools: {available_functions}"

        # Validate arguments field exists and is valid JSON
        if "arguments" in function_data:
            arguments_str = function_data["arguments"]
            assert isinstance(arguments_str, str), f"Tool call {i} arguments should be a string, got {type(arguments_str)}"

            # Validate that arguments is valid JSON
            try:
                arguments_obj = json.loads(arguments_str)
                assert isinstance(arguments_obj, dict), f"Tool call {i} arguments should parse to a dict, got {type(arguments_obj)}"
                logging.info(f"Tool call {i} - Function: {function_name}, Arguments: {arguments_obj}")
            except json.JSONDecodeError as e:
                assert False, f"Tool call {i} arguments is not valid JSON: {e}, arguments: {arguments_str}"
        else:
            # If no arguments field, that's also valid (some functions have no parameters)
            logging.info(f"Tool call {i} - Function: {function_name}, No arguments provided")

        # Validate ID format (should be non-empty string)
        assert isinstance(tool_call["id"], str), f"Tool call {i} id should be a string, got {type(tool_call['id'])}"
        assert len(tool_call["id"]) > 0, f"Tool call {i} id should not be empty"


def tool_call_test_func(server, model_name, stream=False, request_id=None):

    url = f"{server}/openai/v1/chat/completions?id={request_id}"

    # Get test cases from gen_tools_prompt
    test_prompts = gen_tools_prompt(model_name, stream=stream)

    results = []
    had_finished =False

    # Loop through each test case
    for case_idx, payload in enumerate(test_prompts):
        logging.info(f"Testing case {case_idx+1}/{len(test_prompts)} - stream: {stream}")

        try:
            with requests.post(url, json=payload, stream=True, timeout=30) as response:
                assert response.status_code == 200

                # Parse response
                tool_calls_found = []
                content_parts = []

                # Get tool_choice from payload for validation
                tool_choice = payload.get("tool_choice", "auto")
                tools = payload.get("tools", [])

                if stream:
                    # Streaming response processing
                    for line in response.iter_lines():
                        chunk = parse_stream_helper(line=line)
                        if not chunk:
                            continue

                        try:
                            chunk_data = json.loads(chunk)
                            choice = chunk_data["choices"][0]
                            delta = choice.get("delta", {})

                            # Collect content
                            if delta.get("content"):
                                content_parts.append(delta["content"])

                            # Collect tool calls
                            if delta.get("tool_calls"):
                                for tool_call in delta["tool_calls"]:
                                    # Handle streaming tool calls properly
                                    if tool_call.get("id") and tool_call.get("function", {}).get("name"):
                                        # New tool call
                                        tool_calls_found.append(tool_call)
                                    elif tool_calls_found and tool_call.get("function", {}).get("arguments"):
                                        # Append arguments to last tool call
                                        last_tool = tool_calls_found[-1]
                                        if "arguments" not in last_tool["function"]:
                                            last_tool["function"]["arguments"] = ""
                                        last_tool["function"]["arguments"] += tool_call["function"]["arguments"]

                            # Check finish reason
                            if choice.get("finish_reason"):
                                if tool_choice == "none":
                                    assert choice["finish_reason"] in ["stop", "length"], f"Expected stop/length but got {choice['finish_reason']}"
                                    had_finished = True
                                elif tool_choice in ["required", "auto"]:
                                    if tool_calls_found:
                                        assert choice["finish_reason"] == "tool_calls", f"Expected tool_calls but got {choice['finish_reason']}"
                                    else :
                                        assert choice["finish_reason"] == "stop", f"Expected tool_calls but got {choice['finish_reason']}"
                                    had_finished = True

                        except json.JSONDecodeError as e:
                            logging.error(f"JSON decode error: {e}, chunk: {chunk}")
                            continue
                else:
                    # Non-streaming response - read entire response body
                    response_data = response.json()
                    choice = response_data["choices"][0]
                    message = choice["message"]

                    if message.get("content"):
                        content_parts.append(message["content"])
                    if message.get("tool_calls"):
                        tool_calls_found.extend(message["tool_calls"])

                    if tool_choice == "none":
                        assert choice["finish_reason"] in ["stop", "length"]
                        had_finished = True
                        assert len(tool_calls_found)==0, "Should not have tool calls when tool_choice is none"
                    elif tool_choice in ["required", "auto"]:
                        if tool_calls_found:
                            assert choice["finish_reason"] == "tool_calls"
                        had_finished = True

                assert had_finished, "The response did not finish properly"
                logging.info(f"Case {case_idx + 1} completed - Found {len(tool_calls_found)} tool calls, content length: {len(''.join(content_parts))}")

                # Validate tool calls structure and content (simplified version)
                if tool_calls_found:
                    validate_tool_calls(tool_calls_found, tools)

                # Store result
                case_result = {
                    "case_index": case_idx + 1,
                    "tool_calls_found": len(tool_calls_found),
                    "tool_calls": tool_calls_found,
                    "content": ''.join(content_parts)
                }
                results.append(case_result)

                logging.info(f"Tool call test completed successfully for case {case_idx + 1}")

        except Exception as exc:
            logging.error(f"error: {exc}")
            assert 0

    return results


tool_call_model_name = "zlm-chat-v1.2.2-fp8"

def test_tool_zlm_stream_5s():

    results = tool_call_test_func(config.SERVER, tool_call_model_name, stream=True)

    print(f"测试完成: 共执行 {len(results)} 个案例")
    # print result
    for result in results:
        print(json.dumps(result, ensure_ascii=False, indent=2))

def test_tool_zlm_nonstream_5s():

    results = tool_call_test_func(config.SERVER, tool_call_model_name, stream=False)

    # print result
    for result in results:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    duration = '2s'
    model_name = "zlm-"
    server = "http://0.0.0.0:8080"
    main_func(server, 'zlm', 'chat', True, model_name, duration, None)
    main_func(server, 'zlm', 'chat', False, model_name, duration, None)
    main_func(server, 'zlm', 'text', True, model_name, duration, None)
    main_func(server, 'zlm', 'text', False, model_name, duration, None)
    model_name = "zroleplay"
    main_func(server, 'zrole', 'chat', True, model_name, duration, None)
    main_func(server, 'zrole', 'chat', False, model_name, duration, None)
    # finish_reason = length
    main_func(server, 'zlm', 'chat', True, 'zlm-', '5s', None, 'length')
    main_func(server, 'zlm', 'chat', False, 'zlm-', '5s', None, 'length')
    main_func(server, 'zlm', 'text', True, 'zlm-', '5s', None, 'length')
    main_func(server, 'zlm', 'text', False, 'zlm-', '5s', None, 'length')
    main_func(server, 'zrole', 'chat', True, 'zroleplay', '5s', None, 'length')
    main_func(server, 'zrole', 'chat', False, 'zroleplay', '5s', None, 'length')
