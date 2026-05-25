import time
import asyncio
from exector.service_exector import stop_service_backend, prepare_service_params, post_process_service, service_target_func
from scheduler.common import multiprocessing_common, save_process_info
from scheduler.cmd_scheduler import exec_cmds
from mpcomm.operator import empty_mpdata_factory, remove_mpdata, mpdata_status, mpdata, mpdata_keys
from mpcomm.common import DATA_TYPE_CMD, DATA_TYPE_SERVICE, INIT, RUNNING, SUCCESS, ERROR, UNENOUGH_RESOURCES, STOPPED, RESOURCE_TYPE_SAME_IP
from jobs.base_job import BaseJob
from jobs.base_job import JOB_STATUS_INIT, JOB_STATUS_CANCELED, JOB_STATUS_RUNNING, JOB_STATUS_FINISHED, JOB_STATUS_FAILED
from jobs.local_job_operator import save_local_job_info, get_local_job_by_id, remove_local_job, get_local_jobs_by_user_tag
from db.rds.models.busi_instance_model import BUSI_TYPE_JOB, BUSI_TYPE_SERVICE, BUSI_TYPE_CMD
from db.rds.busi_db_operation import delete_busi_instance
from exector.log_exector import get_log


def prepare_job_params(job, cmds, service_status):
    service_cmds = job.replace_cmd_placeholder(service_status.get('result', {}).get('service', None), cmds)
    return service_cmds

async def post_process_job(job):
    # TODO 优化返回，result也是个字段，具体内容写到message里去
    process = job.cmd_process
    if process is None:
        return {"status": "failed", "result": "cmd_process is None"}
    start_time = time.time()
    while time.time()-start_time < 60*60*12:
        if not process.is_alive():
            break
        await asyncio.sleep(10)
    cmd_mpdata = mpdata(job.job_id, DATA_TYPE_CMD)
    if cmd_mpdata.status != SUCCESS:
        return {"status": "failed", "result": {"cmd_id": job.job_id, "message": cmd_mpdata.extra_infos.get("error_message"), "log": cmd_mpdata.extra_infos.get("error_log")} }
    result = cmd_mpdata.extra_infos.get("cmd_result")
    if process.is_alive():
        process.kill() ## 超时强制停止进程
    if job.cmd_resource_type == RESOURCE_TYPE_SAME_IP:
        job.cmd_last_node_ip = cmd_mpdata.extra_infos.get("node_ip", None)
    return {"status": "success", "result": result}

async def exec_job(job: BaseJob):
    results = job.results
    complete_cmd_nums = 0
    complete_service_nums = 0
    save_local_job_info(job)
    # 初始化共享内存
    if job.need_services():
        empty_mpdata_factory(job.job_id, DATA_TYPE_SERVICE)
    empty_mpdata_factory(job.job_id, DATA_TYPE_CMD)
    job.record_internal_status(True, status = JOB_STATUS_RUNNING)
    try:
        await job.prepare_params()
        services = job.create_job_services()
        cmds = job.create_job_cmds()
        service_ins = None
        for service_idx, service in services.items():
            # 重放前置检查，如果result中已经有相关服务则跳过运行
            if job.results.get(service_idx, None):
                continue

            ## job start service
            if not is_job_running(job):
                break
            ## prepare_service_params/multiprocessing_common/record_internal_status 三步在一次完成，不使用协程
            service_status = {}
            if service is not None:
                service_ins, err_message = prepare_service_params(service, job.job_id)
                if service_ins is None:
                    job.record_internal_status(True, status=JOB_STATUS_FAILED, results=err_message)
                    return err_message
                service_process = multiprocessing_common(service_target_func, [service_ins])
                save_process_info(BUSI_TYPE_SERVICE, job.job_id, service_process)
                job.record_internal_status(False, service_idx=service_idx, service_id=service_ins.service_id, service_process=service_process)
                service_status = await post_process_service(service_ins)
                if service_status.get('status', None) != 'success':
                    results[service_idx] = service_status
                    job.record_internal_status(True, status=JOB_STATUS_FAILED)
                    break
                complete_service_nums += 1
                job.record_internal_status(False, complete_service_nums=complete_service_nums)

            ## job run cmd
            if not is_job_running(job):
                break
            ## prepare_job_params/multiprocessing_common/record_internal_status 三步在一次完成，不使用协程
            service_cmds = prepare_job_params(job, cmds[service_idx], service_status)
            job.record_internal_status(False, cmds=service_cmds, service_idx=service_idx)
            cmd_process = multiprocessing_common(exec_cmds, (job, service_cmds))
            save_process_info(BUSI_TYPE_JOB, job.job_id, cmd_process)
            job.record_internal_status(False, cmd_process=cmd_process)
            result = await post_process_job(job)
            results[service_idx] = result
            if result.get("status", "failed") != "success":
                if service_ins is not None:
                    await stop_service_backend(service_ins.service_id, is_remove_mpdata=False)
                job.record_internal_status(True, status=JOB_STATUS_FAILED)
                break
            complete_cmd_nums += len(service_cmds)
            job.record_internal_status(True, results=results, completed_cmd_nums=complete_cmd_nums)
            if service_ins is not None:
                await stop_service_backend(service_ins.service_id)
    except Exception as e:
        print(e)
        # 如果cmd发生异常时，需要主动停service
        if service_ins is not None:
            await stop_service_backend(service_ins.service_id, is_remove_mpdata=False)
        return {"status": "failed", "result": str(e)}
    finally:
        if job.status != JOB_STATUS_CANCELED:
            job.notify_result()
        await job.release_job_custom_resource()

    if is_job_running(job):
        job.record_internal_status(True, status=JOB_STATUS_FINISHED)
    
    return encode_results(results)

def is_job_running(job):
    if job is None:
        return False
    return job.status == JOB_STATUS_RUNNING

async def get_job_info(job_id):
    job = get_local_job_by_id(job_id)
    if job is None:
        return {"status": "failed", "message": "can not find Job"}
    if len(job.results) != 0:
        return {"status": "success", "service_process": 100, "cmd_process": 100, "result": encode_results(job.results)}
    
    service_process = 0
    cmd_process = 0
    if hasattr(job, "all_cmd_nums"):
        completed_cmd_nums = min(job.job_internal_status_kwargs.get("completed_cmd_nums", 0), job.all_cmd_nums)
        if job.all_cmd_nums == completed_cmd_nums:
            cmd_process = 100
        else:
            cmd_process = int(completed_cmd_nums/job.all_cmd_nums*100)
    else:
        cmd_process = 100

    if hasattr(job, "all_service_nums"):
        complete_service_nums = min(job.job_internal_status_kwargs.get("complete_service_nums", 0), job.all_service_nums)
        if job.all_service_nums == complete_service_nums:
            service_process = 100
        else:
            service_process = int(complete_service_nums/job.all_service_nums*100)
    else:
        service_process = 100
    return {"status": "success", "service_process": service_process, "cmd_process": cmd_process}

def _process_mp_data_error(job_id):
    error_actors = []
    job = get_local_job_by_id(job_id)
    if job.need_services():
        mp_data_service = mpdata(job_id, DATA_TYPE_SERVICE)
    else:
        mp_data_service = None
    mp_data_cmd = mpdata(job_id, DATA_TYPE_CMD)
    for mp_data in [mp_data_service, mp_data_cmd]:
        if mp_data is not None and mp_data.status in [ERROR, UNENOUGH_RESOURCES, STOPPED]:
            error_actor = {
                "error_actor_id": mp_data.extra_infos.get("error_actor_id", None),
                "error_actor_id_type": mp_data.extra_infos.get("error_actor_id_type"),
                "error_message": mp_data.extra_infos.get("error_message")
            }
            error_actors.append(error_actor)
    return error_actors

async def get_jobs_by_user_tag(user_tag):
    jobs = get_local_jobs_by_user_tag(user_tag)
    jobs_data = []
    current_time = time.time()
    for job in jobs:
        if job.job_id.endswith("#v1"):
            continue
        error_actors = []
        if job.status == JOB_STATUS_FAILED:
            error_actors = _process_mp_data_error(job.job_id)
        # TODO: 当前的任务已运行时间不对，每次刷新调用后端接口，都以当前时间-初始时间，所以即使任务已完成，时间也会一直增加
        elapsed_seconds = current_time - job.create_time if hasattr(job, 'create_time') else 0
        hours = int(elapsed_seconds // 3600)
        minutes = int((elapsed_seconds % 3600) // 60)
        seconds = int(elapsed_seconds % 60)
        elapsed_time = f"{hours}小时{minutes}分钟{seconds}秒" if hours > 0 else f"{minutes}分钟{seconds}秒"
        
        service_process = 0
        cmd_process = 0
        if hasattr(job, "all_cmd_nums"):
            completed_cmd_nums = min(job.job_internal_status_kwargs.get("completed_cmd_nums", 0), job.all_cmd_nums)
            if job.all_cmd_nums == completed_cmd_nums:
                cmd_process = 100
            else:
                cmd_process = int(completed_cmd_nums/job.all_cmd_nums*100)
        else:
            cmd_process = 100

        if hasattr(job, "all_service_nums"):
            complete_service_nums = min(job.job_internal_status_kwargs.get("complete_service_nums", 0), job.all_service_nums)
            if job.all_service_nums == complete_service_nums:
                service_process = 100
            else:
                service_process = int(complete_service_nums/job.all_service_nums*100)
        else:
            service_process = 100

        job_data = {
            'job_id': job.job_id,
            'job_type': job.__class__.__name__,
            'status': job.status,
            'elapsed_time': elapsed_time,
            'cmd_process': cmd_process,
            'service_process': service_process,
            "results": encode_results(job.results),
            "error_actors": error_actors
        }
        jobs_data.append(job_data)
        
    return {"status": "success", "result": jobs_data}

async def remove_job_by_id(job_id):
    job = get_local_job_by_id(job_id)
    if job is None:
        return {"status": "success", "message": "can not find Job"}
    remove_mpdata(job_id, DATA_TYPE_CMD)
    remove_mpdata(job_id, DATA_TYPE_SERVICE)
    remove_local_job(job_id)
    delete_busi_instance(job_id, BUSI_TYPE_JOB)
    return {"status": "success", "message": "remove job success"}

async def cancel_job_by_id(job_id):
    job = get_local_job_by_id(job_id)
    if job is None:
        return {"status": "success", "message": "can not find Job"}
    job.record_internal_status(True, status=JOB_STATUS_CANCELED)
    if job.cmd_process is not None:
        job.cmd_process.kill()
    if job.service_process is not None:
        job.service_process.kill()
    
    await asyncio.sleep(3)
    # 再次尝试杀死进程，防止前一次还未执行到回填进程的代码
    if job.cmd_process is not None:
        job.cmd_process.kill()
    if job.service_process is not None:
        job.service_process.kill()
    
    await asyncio.sleep(5)
    # 删除job内存和数据库记录
    # TODO 考虑数据库删除service, refactor 数据库删除和内存删除对齐
    remove_mpdata(job_id, DATA_TYPE_CMD)
    remove_mpdata(job_id, DATA_TYPE_SERVICE)
    remove_local_job(job_id)
    delete_busi_instance(job_id, BUSI_TYPE_JOB)
    return {"status": "success", "message": "cancel Job success!"}

def encode_results(results):
    resp_resuls = {}
    for k, result in results.items():
        if result.get("status", "failed") != "success":
            return {"status": "failed", "message": "Job fully or partialy failed", "result": results}
        resp_resuls[k] = result.get("result", {})
    return resp_resuls

async def get_job_error_logs(error_actors):
    logs = {"api": "", "worker": "", "cmd": ""}
    for actor in error_actors:
        actor_id = actor.get("error_actor_id", None)
        actor_type = actor.get("error_actor_id_type")
        error_message = actor.get("error_message")
        actor_log = await get_log({"actor_id": actor_id, "log_type": "err", "length": 50}) if actor_id is not None else ""
        logs[actor_type] = f"{error_message}\n{actor_log}".strip()
    return {"status": "success", "result": logs}
    