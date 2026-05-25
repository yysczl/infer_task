
import httpx
from typing import Optional, List
from pydantic_settings import BaseSettings
from pylib.zlog.logger import build_logger
from fastchat.serve.triton_worker_util import (
    TritonModelWorker
)
# from fastchat.utils import build_logger

def init_worker(model_path, model_name):
    api_worker = TritonModelWorker(
        controller_addr=None,
        worker_addr=None,
        worker_id=None,
        no_register=True,
        model_path=model_path,
        model_names=model_name,
        limit_worker_concurrency=None,
        triton_address=None,
        tokenizer=None
    )
    return api_worker


# class OpenaiAppSettings(BaseSettings):
#     # The address of the model controller.
#     controller_address: str = "http://localhost:21001"
#     api_keys: Optional[List[str]] = None
#     worker_address: str = ""


# class ChatbotAppSettings(BaseSettings):
#     # The address of the model controller.
#     controller_address: str = "http://localhost:21001"
#     model_name: str = None
#     worker_address: str = ""

# chatbot_app_settings = ChatbotAppSettings()
# openai_app_settings = OpenaiAppSettings()
# logger = build_logger("zlm_api_server", f"./logs/zlm_api_server.log")

LOGGING_CONFIG: dict = {
    "version": 1,
    "disable_existing_loggers": False,
    "loggers": {
        "uvicorn": {"level": "INFO"},
        "uvicorn.error": {"level": "ERROR"},
        "uvicorn.access": {"level": "INFO"},
    },
}

# httpx default all 5.0
HTTPX_DEFAULT_TIMEOUT_CONFIG = httpx.Timeout(timeout=5.0)
# httpx default 100, 20, 5.0
HTTPX_DEFAULT_LIMITS = httpx.Limits(max_connections=200, max_keepalive_connections=50, keepalive_expiry=0)

# def init_app(app_id, config):
#     if app_id == "chatbot":
#         chatbot_app_settings.controller_address = config["server"]["chatbot"][
#             "controller_address"
#         ]
#         chatbot_app_settings.worker_address = config["server"]["chatbot"][
#             "worker_address"
#         ]
#         chatbot_app_settings.model_name = config["server"]["chatbot"]["model_name"]
#     if app_id == "openai":
#         openai_app_settings.controller_address = config["server"]["chatbot"][
#             "controller_address"
#         ]
#         openai_app_settings.worker_address = config["server"]["chatbot"][
#             "worker_address"
#         ]
