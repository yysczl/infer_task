import requests
import pytest
import config
import logging
import asyncio
import sys
import os
import json
import random
from test_build_request_common import gen_chat_prompt, prompts, gen_chat_prompt_zrole, zrole_prompts


'''
使用说明：
请在FastChat目录下运行 pytest -vvv -k xxx --server http://xx.xxx --serve-mode online --enable-reasoning tests/test_worker_units.py
具体参数说明查看tests/conftest.py
'''



'''
worker_generate_stream 输出结构
ret = {
    "pod_name": pod_name,
    "text": text_outputs,
    "reasoning_text": reason_outputs,
    "error_code": 0,
    "model_version": model_version,
    "usage": {
        "first_cost": first_cost,
        "cost": total_cost,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "cache_hit_ratio": cache_hit_ratio,
    },
    "cumulative_logprob": [
        output.cumulative_logprob for output in request_output.outputs
    ],
    "logprobs": {"content": token_logprobs} if logprobs else None,
    "finish_reason": None,  # only the last item set finish_reason value
}
'''
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from worker_params_utils import get_gen_params

def worker_stream_request(model, server, extra_params={}):
    messages = "todo"
    if model == "zlm":
        prompt = random.choice(prompts['2s'])
        api_prompt = gen_chat_prompt(model=model, content=prompt)
        messages = api_prompt.get("messages", None)
    elif model == "zroleplay":
        prompt = random.choice(zrole_prompts['2s'])
        api_prompt = gen_chat_prompt_zrole(model=model, content=prompt)
        messages = api_prompt.get("messages", None)
    else:
        raise ValueError(f"invalid model value, {model}")
    gen_params = asyncio.run(get_gen_params(model, server, messages=messages, temperature=1.0, top_p=1.0, stream=True))
    gen_params.update(extra_params)

    url = f"{server}/worker_generate_stream" #接口会返回当前产生的全部内容
    try:
        with requests.post(url, json=gen_params, stream=True, timeout=20) as response:
            assert response.status_code == 200
            final_result = {}
            for line in response.iter_lines():
                chunk = json.loads(line)
                code = chunk.get("error_code", None)
                assert code == 0
                finish_reason = chunk.get("finish_reason", None)
                if finish_reason is not None:
                    final_result = chunk
            return final_result, gen_params
    except Exception as e:
        logging.error(f"error: {e}")
        assert 0

def check_final_response(resp: dict, params: dict, check_mode: str = "online"):
    assert len(resp.get("text", "").strip()) != 0
    assert resp.get("finish_reason", None) in ['stop', 'length']
    if params.get("enable_thinking", False):
        assert len(resp.get("reasoning_text", "").strip()) != 0
        thinking_start_token, thinking_end_token = "<think>", "</think>"
        for idx in range(1, len(thinking_start_token)): ## 检测不会含有类似<thi的前缀和</thi的后缀
            assert not resp.get("text", "").startswith(thinking_start_token[:idx])
            assert not resp.get("reasoning_text", "").startswith(thinking_start_token[:idx])
        for idx in range(1, len(thinking_end_token)): ## 检测不会含有类似<thi的前缀和</thi的后缀
            assert not resp.get("text", "").endswith(thinking_end_token[:idx])
            assert not resp.get("reasoning_text", "").endswith(thinking_end_token[:idx])
    if check_mode == "online":
        assert len(resp.get("pod_name", "")) != 0
        assert len(resp.get("model_version", "")) != 0
        usage = resp.get("usage", None)
        assert isinstance(usage, dict)
        assert isinstance(usage.get("first_cost", None), float) and usage.get("first_cost", None) > 0
        assert isinstance(usage.get("cost", None), float) and usage.get("cost", None) > 0
        assert isinstance(usage.get("completion_tokens", None), int) and usage.get("completion_tokens") > 0

'''
测试内容
正常case
zroleplay模型请求有正常返回结果，暂时zroleplay没有thinking模型，后续有了加上处理
zlm模型无thinking请求有正常返回结果
zlm模型有thinking请求正常返回

参数检查配置化，如果是上到线上的模型，可以检测详细的返回比如pod_name等；本地部署的模型仅测试基本功能

'''

def test_zrole_nothinking():
    resp, params = worker_stream_request("zroleplay", config.SERVER)
    check_final_response(resp, params, config.SERVE_MODE)

def test_zlm_nothinking():
    resp, params = worker_stream_request("zlm", config.SERVER)
    check_final_response(resp, params, config.SERVE_MODE)

def test_zlm_thinking():
    # 手动指定是否支持reasoning模式，如果不指定则跳过
    if not config.REASON_MODE:
        pytest.skip()
    resp, params = worker_stream_request("zlm", config.SERVER, {"enable_thinking": True, "max_new_tokens": 1000})
    check_final_response(resp, params, config.SERVE_MODE)


if __name__ == '__main__':
    worker_stream_request(model="test", server="http://10.33.5.86:xxx")