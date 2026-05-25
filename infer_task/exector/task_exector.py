import asyncio
import time
from tasks.task_param_processor import get_task_processor
from utils.resources import get_task_basic_resources
from scheduler.common import multiprocessing_common, save_process_info
from tasks.task import Task, TASK_INIT, TASK_RUNNING, TASK_STOPPED
from db.rds.models.busi_instance_model import BUSI_TYPE_CMD
from scheduler.cmd_scheduler import exec_task
from mpcomm.operator import empty_mpdata_factory, remove_mpdata, mpdata
from mpcomm.common import DATA_TYPE_CMD, SUCCESS

async def run_task_backend(body_json: dict):
    try:
        task_ins = prepare_task_params(body_json=body_json)
        process = multiprocessing_common(exec_task, [task_ins])
        task_ins.update(task_status = TASK_RUNNING, cmd_process=process)
        save_process_info(BUSI_TYPE_CMD, task_ins.task_id, process)
        result = await post_process_task(task_ins)
        task_ins.update(task_result=result, task_status=TASK_STOPPED)
    except Exception as e:
        print(e)
    finally:
        # task_ins.notify_result()
        # 清除共享内存
        remove_mpdata(task_ins.task_id, DATA_TYPE_CMD)
    return result

def prepare_task_params(body_json: dict) -> Task:    
    task_type = body_json['task-type']
    business = body_json.get("business", None)
    params_processer = get_task_processor(task_type=task_type)
    if params_processer is None:
        return {"status": "failed", "result": f"invalid task_type: {task_type}"}
    envs = {}
    extra_envs = body_json.get("envs", None)
    user_tag = body_json.get('user-tag', "")
    if extra_envs is not None:
        for k, v in extra_envs.items():
            envs[k] = v
    
    resources = body_json.get("resources", {}) | get_task_basic_resources(task_type)
    resources_with_gpus = resources.copy()
    resources_with_gpus['num_gpus'] = body_json.get('num-gpus', 0)
    resources_with_gpus['CUDA_VISIBLE_DEVICES'] = body_json.get('CUDA_VISIBLE_DEVICES', '')
    cmd = params_processer(body_json)
    num_gpus = body_json.get('num-gpus', 0)

    params = {
        'task_type': task_type,
        'business': business,
        'envs': envs,
        'resources': resources,
        'resources_with_gpus': resources_with_gpus,
        'user-tag': user_tag,
        'cmd': cmd,
        'num_gpus': num_gpus,
    }
    
    task_instance = Task(user_tag=user_tag)
    empty_mpdata_factory(task_instance.task_id, DATA_TYPE_CMD)
    task_instance.update(task_params=params)
    return task_instance

async def post_process_task(task_ins):
    process = task_ins.cmd_process
    if process is None:
        return {"status": "failed", "result": "task cmd_process is None"}

    start_time = time.time()
    while time.time()-start_time < 60*60*12:
        if not process.is_alive():
            break
        await asyncio.sleep(10)

    cmd_mpdata = mpdata(task_ins.task_id, DATA_TYPE_CMD)
    if cmd_mpdata.status != SUCCESS:
        return {"status": "failed", "result": {"cmd_id": task_ins.task_id, "message": cmd_mpdata.extra_infos.get("error_message"), "log": cmd_mpdata.extra_infos.get("error_log")} }
    result = cmd_mpdata.extra_infos.get("cmd_result")
    if process.is_alive():
        process.kill() ## 超时强制停止进程
    return {"status": "success", "result": result}
