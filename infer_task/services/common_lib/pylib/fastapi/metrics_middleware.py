from prometheus_client import Counter
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.types import ASGIApp
from .request_id_middleware import get_is_stress

request_counter = Counter('status_codes_counter', 'number of requests of worker', ['method', 'path', 'status_code', 'model_name', "is_stress"])
class MetricsMiddleWare(BaseHTTPMiddleware):
    def __init__(self, app:ASGIApp, model_name:str):
        super().__init__(app)
        self.model_name = model_name

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint):
        method = str(request.method)
        path = request.url.path
        response = await call_next(request)
        status_code = response.status_code
        request_counter.labels(method=method, path=path, status_code=status_code, model_name=self.model_name, is_stress=get_is_stress()).inc()
        return response

