from contextvars import ContextVar
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request

CORRELATION_ID_CTX_KEY = 'correlation_id'
REQUEST_ID_CTX_KEY = 'request_id'
LOG_ID_CTX_KEY = 'log_id'
TRACE_CODE_CTX_KEY = 'trace_code'
UBER_TRACE_ID = 'uber_trace_id'
URI_CTX_KEY = 'uri'
STRSS_FLAG_CTX_KEY = 'stress_flag'  #压测标志位

_request_id_ctx_var: ContextVar[str] = ContextVar(REQUEST_ID_CTX_KEY, default='')
_log_id_ctx_var: ContextVar[str] = ContextVar(LOG_ID_CTX_KEY, default='')
_trace_code_ctx_var: ContextVar[str] = ContextVar(TRACE_CODE_CTX_KEY, default='')
_uri_ctx_var: ContextVar[str] = ContextVar(URI_CTX_KEY, default='')
_uber_trace_id_ctx_var: ContextVar[str] = ContextVar(UBER_TRACE_ID, default='')
_stress_flag_ctx_var: ContextVar[str] = ContextVar(STRSS_FLAG_CTX_KEY, default='')  # 存储压测标志位

import time
def get_request_id() -> str:
    return _request_id_ctx_var.get()

def get_log_id() -> str:
    return _log_id_ctx_var.get()

def get_trace_code() -> str:
    return _trace_code_ctx_var.get()

def get_uri() -> str:
    return _uri_ctx_var.get()

def get_uber_trace_id() -> str:
    return _uber_trace_id_ctx_var.get()

def get_stress_flag() -> str:
    """获取压测标志位"""
    return _stress_flag_ctx_var.get()

def get_is_stress() -> str:
    return "1" if get_stress_flag() else "0"

class RequestIdContextMiddleware(BaseHTTPMiddleware):
    def debug(self, message):
        request_id = get_request_id()
        # print(f"({request_id}) {message}")

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint):
        request_id = request.headers.get('x-request-id', "")
        log_id = request.headers.get('x_bd_logid', "")
        trace_code = request.headers.get('tracecode', "")
        uber_trace_id = request.headers.get('Uber-Trace-Id', "")
        uri = request.url.path
        # 检查特定的压测标识请求头
        stress_flag = request.headers.get('X-Zyb-Ctx-Stress-Flag', "")

        if not request_id:
            request_id = str(uuid.uuid4().hex)
            print(f"Self-Generated request_id: {request_id}")

        request_id_token =  _request_id_ctx_var.set(request_id)
        _stress_flag_ctx_var.set(stress_flag)
        log_id_token = _log_id_ctx_var.set(log_id)
        trace_code_token = _trace_code_ctx_var.set(trace_code)
        uri_token = _uri_ctx_var.set(uri)
        uber_trace_id = _uber_trace_id_ctx_var.set(uber_trace_id)
        self.debug("Request started")
        response = await call_next(request)
        self.debug("Request end")
        assert request_id == get_request_id()

        response.headers["x-request-id"] = get_request_id()
        response.headers["x_bd_logid"] = get_log_id()
        response.headers["tracecode"] = get_trace_code()
        response.headers["Uber-Trace-Id"] = get_uber_trace_id()
        # 根据架构老师建议加上
        response.headers['X-Accel-Buffering'] = "no"
        response.headers['Cache-Control'] = "no-cache"
        # 在响应头中设置压测标识
        if stress_flag:
            response.headers['X-Zyb-Ctx-Stress-Flag'] = stress_flag  # 回传压测标志位
        self.debug(f"headers: {response.headers}")

        # _request_id_ctx_var.reset(request_id_token)
        # _log_id_ctx_var.reset(log_id_token)
        # _trace_code_ctx_var.reset(trace_code_token)
        # _uri_ctx_var.reset(uri_token)
        return response
