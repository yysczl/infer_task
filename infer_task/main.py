import uvicorn
import json
import time
import asyncio
import httpx
from auto_infer_task_initializer import init_auto_infer_task_service, setup_signal_handlers
from db.rds.operation import insert_entrys, text_query
from convertor.db_convertor import convert_data_to_entry, convert_data_to_mysql_query_text
from db.rds.mysql.session import session_instance as mysql_session_instance
from fastapi import FastAPI, Request, BackgroundTasks
from fastapi.responses import JSONResponse
from jobs.v1.pre_product_job import PreProductJob
from jobs.v1.offline_evaluation_job import OfflineEvaluationJob
from jobs.v1.offline_benchmark_job import OfflineBenchmarkJob
from jobs.unit_test_job import UnitTestJob
from jobs.v1.offline_multiturn_benchmark_job import OfflineMultiturnBenchmarkJob
from manager.job_manager import submit_job_to_queue, get_job_queue_status, cancel_job_by_id as cancel_job_by_id_v1, get_jobs_by_user_tag as get_jobs_by_user_tag_v1, remove_job_by_id as remove_job_by_id_v1, get_job_error_logs as get_job_error_logs_v1
from exector.job_exector import cancel_job_by_id, get_jobs_by_user_tag, remove_job_by_id, get_job_error_logs
from exector.service_exector import start_service_backend, stop_service_backend
from exector.task_exector import run_task_backend
from exector.log_exector import get_log_info
from mpcomm.operator import mpdata, mpdata_keys
from mpcomm.common import DATA_TYPE_SERVICE
from contextlib import asynccontextmanager
from utils.ray_resource_monitor import start_ray_monitor, get_ray_resource_info
from utils.logger import LOGGING_CONFIG
from db.rds.daily_stats_db_operation import get_all_app_ids, get_workers_by_app_ids, get_stats_for_visualization
from db.rds.api_busi_db_operation import get_all_api_busi, add_api_busi, update_api_busi
from manager.periodic_task_manager import trigger_daily_stats_manually, trigger_weekly_benchmark_manually
from utils.http_convert import add_http_prefix
from utils.active_ip_counter import ping, get_active_ips, cleanup_inactive_ips

@asynccontextmanager
async def lifespan(app: FastAPI):
    tasks = await init_auto_infer_task_service(app)
    yield
    for task in tasks:
        task.cancel()

app = FastAPI(lifespan=lifespan)

@app.get('/ready')
def ready():
    return 'succ'

@app.post("/start_service")
async def start_service(request: Request, background_tasks: BackgroundTasks):
    body_json = await request.json()
    is_async = request.query_params.get("is_async", "0") == "1"
    user_tag = body_json.get("user-tag", "").strip().lower()
    if user_tag == "" or user_tag == "system":
        return JSONResponse({"status": "failed", "message": f"user_tag: {user_tag} is not supported"})
    if is_async:
        background_tasks.add_task(start_service_backend, body_json)
        result = {"status": "success", "result": "Service start request submitted"}
    else:
        result = await start_service_backend(body_json)
    
    return JSONResponse(result)

@app.post("/stop_service")
async def stop_service(request: Request):
    body_json = await request.json()
    service_id = body_json.get("service-id", None)
    if service_id is None:
        return JSONResponse("{'message': 'unknown service-id'}")
    result = await stop_service_backend(service_id)
    return JSONResponse(result)

@app.post("/run_task")
async def run_task(request: Request):
    body_json = await request.json()
    result = await run_task_backend(body_json)
    return JSONResponse(result)

@app.get("/get_all_services")
async def get_all_services(request: Request):
    shared_dict = {}
    for k in mpdata_keys(DATA_TYPE_SERVICE):
        mp_data = mpdata(k, DATA_TYPE_SERVICE)
        shared_dict[k] = mp_data.extra_infos.get("services_info", {})
        shared_dict[k]['status'] = mp_data.status
        shared_dict[k]['api_actor_ids'] = mp_data.api_service_actor_ids
        shared_dict[k]['worker_actor_ids'] = mp_data.worker_service_actor_ids
        close_time = shared_dict[k].get('close_time', None)
        start_time = shared_dict[k].get('start_time', None)
        if close_time is None or start_time is None:
            shared_dict[k]['res_time'] = -1
        else:
            shared_dict[k]['res_time'] = close_time - (time.time() - start_time)
    return JSONResponse({"status": "success", "result": shared_dict})

@app.post("/get_user_services")
async def get_user_services(request: Request):
    body_json = await request.json()
    user_tag = body_json.get("user-tag", None)
    if user_tag is None:
        return JSONResponse({"status": "failed", "result": "user_tag is missing"})
    shared_dict = {}
    for k in mpdata_keys(DATA_TYPE_SERVICE):
        mp_data = mpdata(k, DATA_TYPE_SERVICE)
        services_info = mp_data.extra_infos.get("services_info", {})
        if services_info.get("user_tag", None) == user_tag:
            shared_dict[k] = services_info
            shared_dict[k]['status'] = mp_data.status
            shared_dict[k]['error_message'] = mp_data.extra_infos.get("error_message", "")
            shared_dict[k]['api_actor_ids'] = mp_data.api_service_actor_ids
            shared_dict[k]['worker_actor_ids'] = mp_data.worker_service_actor_ids
            # 获取service剩余时间
            close_time = shared_dict[k].get('close_time', None)
            start_time = shared_dict[k].get('start_time', None)
            if close_time is None or start_time is None:
                shared_dict[k]['res_time'] = -1
            else:
                shared_dict[k]['res_time'] = close_time - (time.time() - start_time)
    return JSONResponse({"status": "success", "result": shared_dict})

@app.post('/submit_job')
async def submit_job(request: Request, background_tasks: BackgroundTasks):
    body_json = await request.json()
    job_type = body_json.get("job-type", None)
    if job_type == "preproduct":
        job = PreProductJob(body_json)
    elif job_type == "offline_evaluation":
        job = OfflineEvaluationJob(body_json)
    elif job_type == "offline_benchmark":
        job = OfflineBenchmarkJob(body_json)
    elif job_type == "unittest_job":
        job = UnitTestJob(body_json)
    elif job_type == "offline_multi_turn_benchmark":
        job = OfflineMultiturnBenchmarkJob(body_json)
    else:
        return JSONResponse({"status": "failed", "result": "unknown job type"})

    await submit_job_to_queue(job)
    result = job.job_id
    
    return JSONResponse({"status": "success", "result": result})

@app.post('/get_user_jobs')
async def get_user_jobs(request: Request):
    body_json = await request.json()
    user_tag = body_json.get("user-tag", None)
    if user_tag is None:
        return JSONResponse({"status": "failed", "message": "miss job user tag"})
    info = await get_jobs_by_user_tag(user_tag)
    v1_info = get_jobs_by_user_tag_v1(user_tag)
    if v1_info.get("status") == "success" and v1_info.get("result", []):
        info["result"] = info.get("result", []) + v1_info["result"]
    return JSONResponse(info)

@app.post('/remove_jobs_by_id')
async def remove_job(request: Request):
    body_json = await request.json()
    job_id = body_json.get("job-id", None)
    if job_id is None:
        return JSONResponse({"status": "failed", "message": "miss job id"})
    if job_id.endswith("#v1"):
        info = await remove_job_by_id_v1(job_id)
    else:
        info = await remove_job_by_id(job_id)

    return JSONResponse(info)

@app.post('/cancel_job')
async def cancel_job(request: Request):
    body_json = await request.json()
    job_id = body_json.get("job-id", None)
    if job_id is None:
        return JSONResponse({"status": "failed", "result": "miss job id"})
    if job_id.endswith("#v1"):
        info = await cancel_job_by_id_v1(job_id)
    else:
        info = await cancel_job_by_id(job_id)
    return JSONResponse(info)

@app.post('/add_entry')
async def add_entry(request: Request):
    body_json = await request.json()
    entries = convert_data_to_entry(body_json)
    insert_entrys(mysql_session_instance(), entries)

@app.post('/query')
async def query_data(request: Request):
    body_json = await request.json()
    query_text, params = convert_data_to_mysql_query_text(body_json)
    results = text_query(mysql_session_instance(), query_text, params)

    response = []
    for result in results:
        performances = json.loads(result._data[3])
        performances = sorted(performances, key=lambda p: (p['gpu_type'], p['num_gpus'], p['llm_framework'], p['batch'], p['create_time']))
        response.append([result._data[0], result._data[1], result._data[2], performances])
    return JSONResponse(response)

@app.post('/actor_logs')
async def get_actor_log(request: Request):
    '''
    return格式
    {
        "status": "success" / "failed"
        "result": {
            "log": "xxx"
        }
    }
    '''
    body_json = await request.json()
    result = await get_log_info(body_json)
    return JSONResponse(result)

@app.post('/job_error_logs')
async def job_error_logs(request: Request):
    body_json = await request.json()
    job_id = body_json.get("job-id", None)
    error_actors = body_json.get("error_actors", None)
    if job_id is None:
        return JSONResponse({"status": "failed", "result": "miss job id"})
    elif error_actors is None:
        return JSONResponse({"status": "success", "result": {}})
    if job_id.endswith("#v1"):
        info = await get_job_error_logs_v1(job_id, error_actors)
    else:
        info = await get_job_error_logs(error_actors)
    return JSONResponse(info)

@app.post('/proxy_request')
async def proxy_request(request: Request):
    try:
        body_json = await request.json()
        target_host = body_json.get("target_host")
        target_port = body_json.get("target_port")
        path = body_json.get("path", "/")
        method = body_json.get("method", "POST")
        headers = body_json.get("headers", {})
        body = body_json.get("body", {})
        if not target_host or not target_port:
            return JSONResponse({"status": "failed", "message": "Missing target_host or target_port"})
        
        url = add_http_prefix(f"{target_host}:{target_port}{path}")
        request_info = {
            "method": method.upper(),
            "url": url,
            "headers": headers,
            "body": body
        }

        # 创建HTTP客户端
        async with httpx.AsyncClient() as client:
            response = await client.post(url, headers=headers, json=body, timeout=30.0)
            return JSONResponse({
                "status": "success",
                "request": request_info,
                "response": {
                    "status_code": response.status_code,
                    "headers": dict(response.headers),
                    "content": response.text
                }
            })
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.get('/api_busi/list')
async def get_api_busi_list():
    try:
        result = get_all_api_busi()
        return JSONResponse({"status": "success", "result": result})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.post('/api_busi/add')
async def add_api_busi_endpoint(request: Request):
    try:
        body_json = await request.json()
        business = body_json.get("business", "")
        header = body_json.get("header", "{}")
        body = body_json.get("body", "{}")
        
        if not business:
            return JSONResponse({"status": "failed", "message": "业务方名称不能为空"})
        
        new_id = add_api_busi(business, header, body)
        if new_id:
            return JSONResponse({"status": "success", "result": {"id": new_id}})
        else:
            return JSONResponse({"status": "failed", "message": "新增业务方数据失败"})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.post('/api_busi/update')
async def update_api_busi_endpoint(request: Request):
    try:
        body_json = await request.json()
        busi_id = body_json.get("id")
        business = body_json.get("business", "")
        header = body_json.get("header", "{}")
        body = body_json.get("body", "{}")
        
        if not busi_id:
            return JSONResponse({"status": "failed", "message": "缺少业务方ID"})
        if not business:
            return JSONResponse({"status": "failed", "message": "业务方名称不能为空"})
        
        success = update_api_busi(busi_id, business, header, body)
        if success:
            return JSONResponse({"status": "success", "message": "更新成功"})
        else:
            return JSONResponse({"status": "failed", "message": "更新业务方数据失败"})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})


@app.get('/ray_resources')
async def get_ray_resources(request: Request):
    try:
        source = request.query_params.get("source", "manual")
        loop = asyncio.get_running_loop()
        resource_info = await loop.run_in_executor(None, get_ray_resource_info, 10, source)
        return JSONResponse({"status": "success", "result": resource_info})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.get('/job_queue_status')
async def get_queue_status(request: Request):
    """
    获取job队列管理器状态
    
    返回内容包括：
    - waiting_jobs_count: 等待中job数量
    - running_jobs_count: 运行中job数量
    """
    try:
        status = await get_job_queue_status()
        return JSONResponse({"status": "success", "result": status})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.post('/stats/app_ids')
async def get_app_ids(request: Request):
    try:
        body_json = await request.json()
        source = body_json.get("source", "")
        app_ids = get_all_app_ids(source)
        return JSONResponse({"status": "success", "result": app_ids})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.post('/stats/workers')
async def get_workers(request: Request):
    try:
        body_json = await request.json()
        source = body_json.get("source", "")
        app_ids = body_json.get("app_ids", [])
        if not app_ids:
            return JSONResponse({"status": "failed", "message": "缺少 app_ids 参数"})
        workers = get_workers_by_app_ids(source, app_ids)
        return JSONResponse({"status": "success", "result": workers})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.post('/stats/visualization')
async def get_visualization_data(request: Request):
    try:
        body_json = await request.json()
        source = body_json.get("source", "")
        app_ids = body_json.get("app_ids", [])
        start_dt = body_json.get("start_dt")
        end_dt = body_json.get("end_dt")
        
        if not app_ids:
            return JSONResponse({"status": "failed", "message": "缺少 app_ids 参数"})
        
        stats_data = get_stats_for_visualization(
            source=source,
            app_ids=app_ids,
            start_dt=int(start_dt) if start_dt else None,
            end_dt=int(end_dt) if end_dt else None
        )
        return JSONResponse({"status": "success", "result": stats_data})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.post('/trigger_daily_stats')
async def trigger_daily_stats(request: Request):
    """
    手动触发每日 zrole_daily_stats 数据处理任务
    """
    try:
        body_json = await request.json()
        result = await trigger_daily_stats_manually(date_str=body_json.get("date_str", None))
        return JSONResponse({"status": "success", "result": result, "message": "每日stats数据处理已触发"})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.post('/trigger_weekly_benchmark')
async def trigger_weekly_benchmark(request: Request):
    """
    手动触发每周 benchmark job 执行任务
    """
    try:
        await trigger_weekly_benchmark_manually()
        return JSONResponse({"status": "success", "message": "每周benchmark任务已触发"})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.post('/heartbeat')
async def heartbeat(request: Request):
    try:
        ip = request.client.host
        if not ip:
            return JSONResponse({"status": "failed", "message": "无法获取IP地址"})
        ping(ip)
        return JSONResponse({"status": "success", "message": f"心跳已记录: {ip}"})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

@app.get('/active_ips')
async def get_active_ips_list():
    try:
        cleanup_inactive_ips()
        ips = get_active_ips()
        return JSONResponse({"status": "success", "result": ips})
    except Exception as e:
        return JSONResponse({"status": "failed", "message": str(e)})

if __name__ == '__main__':
    start_ray_monitor()
    setup_signal_handlers()
    uvicorn.run(app, host="0.0.0.0", port=18860, log_level="info", log_config=LOGGING_CONFIG)
