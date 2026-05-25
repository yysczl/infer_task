from functools import wraps
import json
from fastchat.serve.metrics import infer_api_metrics
from pylib.fastapi import get_is_stress


def generate_stream_exception_handler(logger):
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            try:
                async for chunk in func(*args, **kwargs):
                    yield chunk
            except ValueError as e:
                logger.error(f"worker generate stream throw exception: {str(e)}")
                ret = {
                        "error_code": 400,
                        "text": "Bad Request", # 统一消息返回，真实报错内容保留在error_message中
                        "error_message": str(e), # 具体错误信息
                    }
                yield json.dumps(ret) + "\n"
            except Exception as exc:
                raise exc
        return wrapper
    return decorator

def api_completions_exception_handler(logger):
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            try:
                return await func(*args, **kwargs)
            except ValueError as exc:
                logger.error(f"api occur exception: {str(exc)}")
                infer_api_metrics.log_error_request({"is_stress": get_is_stress(), "status_code": 400})
                raise exc # TODO 继续吐出异常，后续有重构时有更好的解决方式再重构掉
            except Exception as exc:
                logger.error(f"api occur exception: {str(exc)}")
                infer_api_metrics.log_error_request({"is_stress": get_is_stress(), "status_code": 500})
                raise exc # TODO 继续吐出异常，后续重构时有更好的解决方式再重构掉
        return wrapper
    return decorator

#由于streamresponse内部提前捕获异常并吞掉，所以打点需要在generator处理
def api_stream_generator_exception_handler(logger):
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            try:
                async for chunk in func(*args, **kwargs):
                    yield chunk
            except ValueError as exc:
                logger.error(f"api occur exception: {str(exc)}")
                infer_api_metrics.log_error_request({"is_stress": get_is_stress(), "status_code": 400})
                raise exc # TODO 继续吐出异常，后续有重构时有更好的解决方式再重构掉
            except Exception as exc:
                logger.error(f"api occur exception: {str(exc)}")
                infer_api_metrics.log_error_request({"is_stress": get_is_stress(), "status_code": 500})
                raise exc # TODO 继续吐出异常，后续重构时有更好的解决方式再重构掉
        return wrapper
    return decorator