import aiohttp
import argparse
import logging
import os
import time
import traceback
import uuid

import uvicorn
import yaml
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastchat.serve.metrics import infer_api_metrics, Stats
from fastapi.responses import PlainTextResponse
from prometheus_client import generate_latest

from fastchat.constants import ErrorCode
from fastchat.serve.openai_api_server import RatelimiterConfig, fetch_remote
from fastchat.serve.openai_api_server import app as openai_api
from fastchat.serve.openai_api_server import app_settings as openai_api_settings
from fastchat.serve.zlm_chatbot_api import app as chatbot_api
from fastchat.serve.zlm_chatbot_api import app_settings as chatbot_api_settings
from fastchat.utils import is_valid_http_url
from pydantic.error_wrappers import ValidationError

from pylib.fastapi import RequestIdContextMiddleware, default_exception_handler
from pylib.zlog.logger import LOGGING_CONFIG, build_logger
from urllib.parse import urljoin

app = FastAPI(title="zlm_api")
openai_api.title = "openai_api"
chatbot_api.title = "chatbot_api"

build_logger("infer_api", "infer_api_server")

# add request_context_log middleware
app.add_middleware(RequestIdContextMiddleware)

# exception handle
# TODO fix dup exception log issue
default_exception_handler(openai_api)
default_exception_handler(chatbot_api)
default_exception_handler(app)


@app.get("/ready")
async def ready():
    return "succ"

@app.get("/runtime-metrics")
async def api_metrics(request: Request):
    return PlainTextResponse(generate_latest(registry=infer_api_metrics.registry))

@app.get("/pod-details")
async def pod_details(request: Request):
    worker_addr = request.headers.get("llm-worker-addr", None)
    if not worker_addr or not is_valid_http_url(worker_addr):
        return JSONResponse(
            status_code=400,
            content={"message": f"invalid addr: {worker_addr}"},
        )
    try:
        _ = await fetch_remote(
            urljoin(worker_addr, "/model_details"),
            {},
            "context_length",
            request_fetch_timeout=aiohttp.ClientTimeout(total=1),
        )
    except Exception as e:
        logging.debug(f"pod_details error: {e}")
        return JSONResponse(
                status_code=502,
                content={"message": "unreachable pod"},
            )
    return JSONResponse(
            status_code=200,
            content={"message": "succ"},
        )

app.mount("/openai", openai_api)
app.mount("/chatbot", chatbot_api)


parser = argparse.ArgumentParser(description="ZLM API server.")
parser.add_argument("--config-file", type=str, default="./conf/server.yaml", help="config file path")
# parser.add_argument("--host", type=str, default="localhost", help="host name")
# parser.add_argument("--port", type=int, default=8000, help="port number")
args = parser.parse_args()
logging.info(f"args: {args}")
# conf load
with open(args.config_file, "r") as file:
    config = yaml.safe_load(file)


app.add_middleware(
    CORSMiddleware,
    allow_origins=config["allowed_origins"],
    allow_credentials=config["allow_credentials"],
    allow_methods=config["allowed_methods"],
    allow_headers=config["allowed_headers"],
)

# redis related configs
redis_host = config.get("redis_host", None)
redis_port = config.get("redis_port", None)
redis_db = config.get("redis_db", None)
redis_pwd = config.get("redis_pwd", None)
redis_socket_timeout = config.get("redis_socket_timeout", None)
redis_command_timeout = config.get("redis_command_timeout", None)
redis_socket_connect_timeout = config.get("redis_socket_connect_timeout", None)

for server_name in config["server"]:
    server_config = config["server"][server_name]

    model_name = server_config.get("model_name")
    if model_name is None:
        raise ValueError(f"model_name is empty, {model_name}")

    controller_address = server_config.get("controller_address", None)

    worker_address = server_config.get("worker_address", None)
    if worker_address is None:
        raise ValueError(f"worker_address is empty, {worker_address}")

    worker_address_by_group = server_config.get("worker_address_by_group", None)
    worker_address_by_group_real = {}
    if worker_address_by_group is not None:
        if not isinstance(worker_address_by_group, dict):
            raise ValueError(f"worker_address_by_group not dict, {worker_address_by_group}")

        for group_name, worker_addr in worker_address_by_group.items():
            worker_address_by_group_real[group_name.lower()] = worker_addr
            if not isinstance(group_name, str):
                raise ValueError(f"worker_address_by_group group name not str, group: {group_name}, {worker_address_by_group}")

    worker_address_by_group_pct = server_config.get("worker_address_by_group_pct", None)

    worker_address_by_group_pct_real = {}
    if worker_address_by_group_pct is not None:
        if not isinstance(worker_address_by_group_pct, dict):
            raise ValueError(f"worker_address_by_group_pct not dict, {worker_address_by_group_pct}")
        for group_name, item_list in worker_address_by_group_pct.items():
            if not isinstance(group_name, str):
                raise ValueError(f"worker_address_by_group_pct group name not str, group_name: {group_name}, {worker_address_by_group_pct}")
            if not isinstance(item_list, list):
                raise ValueError(f"worker_address_by_group_pct group value type not list, value: {item_list}, {worker_address_by_group_pct}")
            total_pct = 0
            worker_address_by_group_pct_real[group_name] = []
            for each_item in item_list:
                if not isinstance(each_item, dict):
                    raise ValueError(f"worker_address_by_group_pct value not list of dict, value: {each_item}, {worker_address_by_group_pct}")
                if "pct" not in each_item or "worker" not in each_item:
                    raise ValueError(f"worker_address_by_group_pct pct/worker not found, value: {each_item}, {worker_address_by_group_pct}")
                standard_item = {}
                for key, value in each_item.items():
                    standard_item[key.lower()] = value
                    if key.lower() == "pct":
                        # 支持整数和小数百分比
                        if not isinstance(value, (int, float)):
                            raise ValueError(f"worker_address_by_group_pct percent must be number (int or float): value: {value}, {worker_address_by_group_pct}")
                        # 转换为小数，支持精度到 0.01
                        try:
                            pct_value = float(value)
                            # 四舍五入到两位小数
                            pct_value = round(pct_value * 100) / 100
                            standard_item[key.lower()] = pct_value
                            if pct_value > 100 or pct_value < 0:
                                raise ValueError(f"worker_address_by_group_pct percent should >= 0 and <= 100: value: {pct_value}, {worker_address_by_group_pct}")
                            total_pct += pct_value
                        except (ValueError, TypeError) as e:
                            raise ValueError(f"worker_address_by_group_pct percent conversion error: value: {value}, error: {str(e)}")
                worker_address_by_group_pct_real[group_name].append(standard_item)
            # 对于小数百分比，允许小误差（精度到 0.01）
            if abs(total_pct - 100) > 0.01:
                raise ValueError(f"worker_address_by_group_pct, total_pct should be 100, now: {total_pct}, {worker_address_by_group_pct}")

    route_stricky_session = server_config.get("route_stricky_session", False)
    route_stricky_session_grey_pct_by_group = server_config.get("route_stricky_session_grey_pct_by_group", None)

    # 读取 forward_request_model_group 配置
    forward_request_model_group = server_config.get("forward_request_model_group", None)
    if forward_request_model_group is not None:
        if not isinstance(forward_request_model_group, list):
            raise ValueError(f"forward_request_model_group must be list, now: {forward_request_model_group}")
        for model_pattern in forward_request_model_group:
            if not isinstance(model_pattern, str):
                raise ValueError(f"forward_request_model_group item must be str, now: {model_pattern}")
    if route_stricky_session_grey_pct_by_group is not None:
        if not isinstance(route_stricky_session_grey_pct_by_group, dict):
            raise ValueError(f"route_stricky_session_grey_pct_by_group must be dict, now: {route_stricky_session_grey_pct_by_group}")
        for group_name, pct in route_stricky_session_grey_pct_by_group.items():
            if not isinstance(group_name, str):
                raise ValueError(f"route_stricky_session_grey_pct group name must be str, now: {group_name}")
            if not isinstance(pct, (float, int)):
                raise ValueError(f"route_stricky_session_grey_pct percent must be float, now: {pct}")
            if pct < 0 or pct > 100:
                raise ValueError(f"route_stricky_session_grey_pct percent must >= 0 and <= 100, now: {pct}")

    api_keys = server_config.get("api_keys", None)

    redis_key_prefix_ratelimit_worker_throughput = server_config.get("redis_key_prefix_ratelimit_worker_throughput", None)
    redis_key_ttl_ratelimit_worker_throughput = server_config.get("redis_key_ttl_ratelimit_worker_throughput", None)
    if redis_key_ttl_ratelimit_worker_throughput is not None:
        if not isinstance(redis_key_ttl_ratelimit_worker_throughput, int):
            raise ValueError(f"redis_key_ttl_ratelimit_worker_throughput must be int")
        if redis_key_ttl_ratelimit_worker_throughput < 0:
            raise ValueError(f"redis_key_ttl_ratelimit_worker_throughput must >= 0")
    worker_completion_throughput_threshold = server_config.get("worker_completion_throughput_threshold", None)
    if worker_completion_throughput_threshold is not None:
        if not isinstance(worker_completion_throughput_threshold, (float, int)):
            raise ValueError(f"worker_completion_throughput_threshold must be float")
        if worker_completion_throughput_threshold < 0:
            raise ValueError(f"worker_completion_throughput_threshold must >= 0")

    calc_worker_completion_throughput_in_average = server_config.get("calc_worker_completion_throughput_in_average", False)
    calc_worker_completion_throughput_in_average = bool(calc_worker_completion_throughput_in_average)

    calc_worker_completion_throughput_max_items = server_config.get("calc_worker_completion_throughput_max_items", None)
    if calc_worker_completion_throughput_in_average and calc_worker_completion_throughput_max_items is not None:
        if not isinstance(calc_worker_completion_throughput_max_items, int):
            raise ValueError(f"calc_worker_completion_throughput_max_items must be int")
        if calc_worker_completion_throughput_max_items < 0:
            raise ValueError(f"calc_worker_completion_throughput_max_items must > 0")

    http_client_connections_limit = server_config.get("http_client_connections_limit", None)
    if http_client_connections_limit is not None:
        if not isinstance(http_client_connections_limit, int):
            raise ValueError(f"http_client_connections_limit must be int")
        if http_client_connections_limit < 0:
            raise ValueError(f"http_client_connections_limit must >= 0")

    http_client_keepalive_timeout = server_config.get("http_client_keepalive_timeout", None)
    if http_client_keepalive_timeout is not None:
        if not isinstance(http_client_keepalive_timeout, int):
            raise ValueError(f"http_client_keepalive_timeout must be int")
        if http_client_keepalive_timeout < 0:
            raise ValueError(f"http_client_keepalive_timeout must >= 0")

    http_client_ttl_dns_cache = server_config.get("http_client_ttl_dns_cache", None)
    if http_client_ttl_dns_cache is not None:
        if not isinstance(http_client_ttl_dns_cache, int):
            raise ValueError(f"http_client_ttl_dns_cache must be int")
        if http_client_ttl_dns_cache < 0:
            raise ValueError(f"http_client_ttl_dns_cache must >= 0")

    # 验证 ratelimiter_config_by_worker_group 配置
    ratelimiter_config_by_worker_group = server_config.get("ratelimiter_config_by_worker_group", None)
    ratelimiter_config_by_worker_group_real = {}
    if ratelimiter_config_by_worker_group is not None:
        if not isinstance(ratelimiter_config_by_worker_group, dict):
            raise ValueError(f"ratelimiter_config_by_worker_group must be dict")
        for group_name, ratelimiter_config in ratelimiter_config_by_worker_group.items():
            if not isinstance(group_name, str):
                raise ValueError(f"ratelimiter_config_by_worker_group group name must be str")
            if not isinstance(ratelimiter_config, dict):
                raise ValueError(f"ratelimiter_config_by_worker_group group value must be dict")
            throughput_threshold = ratelimiter_config.get("throughput_threshold", None)
            if throughput_threshold is not None:
                if not isinstance(throughput_threshold, float):
                    raise ValueError(f"ratelimiter_config_by_worker_group group value throughput_threshold must be float")
            calc_average = ratelimiter_config.get("calc_average", None)
            if calc_average is not None:
                if not isinstance(calc_average, bool):
                    raise ValueError(f"ratelimiter_config_by_worker_group group value calc_average must be bool")
            max_items = ratelimiter_config.get("max_items", None)
            if max_items is not None:
                if not isinstance(max_items, int):
                    raise ValueError(f"ratelimiter_config_by_worker_group group value max_items must be int")
            ttl = ratelimiter_config.get("ttl", None)
            if ttl is not None:
                if not isinstance(ttl, int):
                    raise ValueError(f"ratelimiter_config_by_worker_group group value ttl must be int")
            ratelimiter_config_item = RatelimiterConfig(throughput_threshold=throughput_threshold, calc_average=calc_average, max_items=max_items, ttl=ttl)
            ratelimiter_config_by_worker_group_real[group_name.lower()] = ratelimiter_config_item

    if server_name == "openai":
        openai_api_settings.controller_address = controller_address
        openai_api_settings.worker_address = worker_address
        openai_api_settings.api_keys = api_keys
        openai_api_settings.model_name = model_name

        if worker_address_by_group is not None:
            openai_api_settings.worker_address_by_group = worker_address_by_group_real
        if worker_address_by_group_pct is not None:
            openai_api_settings.worker_address_by_group_pct = worker_address_by_group_pct_real

        if route_stricky_session is not None:
            openai_api_settings.route_stricky_session = route_stricky_session

        if route_stricky_session_grey_pct_by_group is not None:
            openai_api_settings.route_stricky_session_grey_pct_by_group = route_stricky_session_grey_pct_by_group

        # 设置 forward_request_model_group
        if forward_request_model_group is not None:
            openai_api_settings.forward_request_model_group = forward_request_model_group

        if api_keys is not None:
            openai_api_settings.api_keys = api_keys

        openai_api_settings.redis_host = redis_host
        openai_api_settings.redis_port = redis_port
        openai_api_settings.redis_db = redis_db
        if redis_pwd is not None:
            openai_api_settings.redis_pwd = redis_pwd
        if redis_socket_timeout is not None:
            openai_api_settings.redis_socket_timeout = redis_socket_timeout
        if redis_command_timeout is not None:
            openai_api_settings.redis_command_timeout = redis_command_timeout
        if redis_socket_connect_timeout is not None:
            openai_api_settings.redis_socket_connect_timeout = redis_socket_connect_timeout

        if redis_key_ttl_ratelimit_worker_throughput is not None:
            openai_api_settings.redis_key_ttl_ratelimit_worker_throughput = redis_key_ttl_ratelimit_worker_throughput
        if redis_key_prefix_ratelimit_worker_throughput is not None:
            openai_api_settings.redis_key_prefix_ratelimit_worker_throughput = redis_key_prefix_ratelimit_worker_throughput
        if worker_completion_throughput_threshold is not None:
            openai_api_settings.worker_completion_throughput_threshold = worker_completion_throughput_threshold

        openai_api_settings.calc_worker_completion_throughput_in_average = calc_worker_completion_throughput_in_average
        if calc_worker_completion_throughput_max_items is not None:
            openai_api_settings.calc_worker_completion_throughput_max_items = calc_worker_completion_throughput_max_items

        if ratelimiter_config_by_worker_group is not None:
            openai_api_settings.ratelimiter_config_by_worker_group = ratelimiter_config_by_worker_group_real

        if http_client_connections_limit is not None:
            openai_api_settings.http_client_connections_limit = http_client_connections_limit
        if http_client_keepalive_timeout is not None:
            openai_api_settings.http_client_keepalive_timeout = http_client_keepalive_timeout
        if http_client_ttl_dns_cache is not None:
            openai_api_settings.http_client_ttl_dns_cache = http_client_ttl_dns_cache

    elif server_name == "chatbot":
        chatbot_api_settings.controller_address = controller_address
        chatbot_api_settings.worker_address = worker_address
        chatbot_api_settings.api_keys = api_keys
        chatbot_api_settings.model_name = model_name

        if api_keys is not None:
            chatbot_api_settings.api_keys = api_keys
    else:
        logging.warning(f"unknown server config: {server_name}, {server_config}")

import copy
openai_api_settings_copy = copy.deepcopy(openai_api_settings)
openai_api_settings_copy.redis_pwd = "******"
chatbot_api_settings_copy = copy.deepcopy(chatbot_api_settings)

logging.info(
    f"openai_api_settings: {openai_api_settings_copy}, chatbot_api_settings: {chatbot_api_settings_copy}"
)

if __name__ == "__main__":
    # uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    uvicorn.run(
        "fastchat.serve.zlm_api_server:app",
        host=config["host"],
        port=config["port"],
        log_level="info",
        workers=config["worker_num"],
        log_config=LOGGING_CONFIG,
        # potential fix for "send data fail as state is ERROR", see: https://github.com/AUTOMATIC1111/stable-diffusion-webui/issues/10510
        # timeout_keep_alive=0,
    )
