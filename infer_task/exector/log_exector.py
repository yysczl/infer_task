'''
获得ray日志
由于获得ray日志时也会产生连接ray的句柄，如果在主进程中直接获得日志
会导致其他进程继承该句柄导致无法连接到ray，因此获得ray日志使用类似于命令的方式获得，但简化流程，无需调度器而仅仅单开一个进程
'''
from utils.ray_log import get_actor_log
from concurrent.futures import ProcessPoolExecutor

# TODO 优化成常驻进程，通过进程通信的方式获得传递log
async def get_log_info(request):
    params, error_msg = await prepare_params(request)
    if params is None:
        return {"status": "failed", "result": {"log": error_msg}}
    try:
        result = await get_log(params)
        return {"status": "success", "result": {"log": result}}
    except Exception as e:
        print(e)
        return {"status": "failed", "result": {"log": f"get log error: {e}"}}

async def prepare_params(request):
    actor_id = request.get("actor_id", None)
    log_type = request.get("log_type", "")
    if actor_id is None:
        return None, "empty actor id"
    if log_type not in ["err", "out"]:
        return None, f"unknown log type {log_type}"
    params = {
        "actor_id": actor_id,
        "log_type": log_type,
        "length": int(request.get("length", 50))
    }
    return params, ""

async def get_log(params):
    with ProcessPoolExecutor() as executor:
        future = executor.submit(get_actor_log, params)
        return future.result()

