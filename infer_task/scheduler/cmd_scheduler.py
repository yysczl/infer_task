import ray
import os
import time
from actors.customv2 import CustomV2Actor
from scheduler.common import _check_actor_alive, _get_actor_id
from mpcomm.operator import update_mpdata_info
from mpcomm.common import DATA_TYPE_CMD, UNENOUGH_RESOURCES, ERROR, SUCCESS, RUNNING
from utils.ray_log import get_actor_log


def exec_cmds(job, cmds):
    params = job.get_extra_params()
    envs = {}
    resources_with_gpus = params.get('resources', {}).copy()
    resources_with_gpus['num_gpus'] = params.get('cmd-num-gpus', 0)
    resources_with_gpus['CUDA_VISIBLE_DEVICES'] = params.get('CUDA_VISIBLE_DEVICES', "")
    actor = CustomV2Actor.options(num_gpus=params.get('cmd-num-gpus', 0), resources=params.get('resources', None)).remote(envs, resources_with_gpus, job)
    start_time = time.time()
    while not _check_actor_alive(actor=actor):
        ## 检查节点上是否处于未就绪状态，如果30s未就绪则退出，避免出现无足够资源时长等待
        if time.time()-start_time > 30:
            update_mpdata_info(job.job_id, DATA_TYPE_CMD, status=UNENOUGH_RESOURCES, extra_infos={"error_message": "cmd没有足够资源部署",  "error_actor_id_type": "cmd"})
            ray.kill(actor)
            return
        time.sleep(2)
    actor_id = _get_actor_id(actor)
    node_ip = ray.get(actor.node_ip.remote())
    update_mpdata_info(job.job_id, DATA_TYPE_CMD, status=RUNNING, add_running_actor_id=actor_id, cmd_actor_id=actor_id, extra_infos={"node_ip": node_ip})

    # 占用资源
    if not (is_held := ray.get(actor.hold_resources.remote())):
        error_log = get_actor_log({"actor_id": actor_id, "length": 100, "log_type": "err"})
        update_mpdata_info(job.job_id, DATA_TYPE_CMD, status=ERROR,
                               remove_running_actor_id=actor_id, extra_infos={"error_message": "cmd资源不足", "error_actor_id": actor_id, "error_actor_id_type": "cmd", "error_log": error_log})
        ray.shutdown()
        return
    
    # 执行任务
    cmd_result = True
    for cmd in cmds:
        cmd_result = ray.get(actor.start.remote(cmd))
        if not cmd_result:
            error_log = get_actor_log({"actor_id": actor_id, "length": 100, "log_type": "err"})
            update_mpdata_info(job.job_id, DATA_TYPE_CMD, status=ERROR, 
                               remove_running_actor_id=actor_id, extra_infos={"error_message": "cmd执行异常退出", "error_actor_id": actor_id, "error_actor_id_type": "cmd", "error_log": error_log})
            break
        time.sleep(1) # 等待一秒后继续执行
    
    if cmd_result:
        result = ray.get(actor.generate_result.remote())
        update_mpdata_info(job.job_id, DATA_TYPE_CMD, status=SUCCESS, remove_running_actor_id=actor_id, extra_infos={"cmd_result": result})
    
    # 释放资源
    ray.get(actor.release_resources.remote())
    ray.shutdown()

def exec_task(task_instance):
    num_gpus = task_instance.task_params.get("num_gpus", 0)
    resources = task_instance.task_params.get("resources", {})
    envs = task_instance.task_params.get("envs", {})
    resources_with_gpus = task_instance.task_params.get("resources_with_gpus", {})
    cmd = task_instance.task_params.get("cmd", [])

    actor = CustomV2Actor.options(num_gpus=num_gpus, resources=resources).remote(envs, resources_with_gpus, None)
    start_time = time.time()
    while not _check_actor_alive(actor=actor):
        ## 检查节点上是否处于未就绪状态，如果30s未就绪则退出，避免出现无足够资源时长等待
        if time.time()-start_time > 30:
            update_mpdata_info(task_instance.task_id, DATA_TYPE_CMD, status=UNENOUGH_RESOURCES, extra_infos={"error_message": "task cmd没有足够资源部署", "error_actor_id_type": "cmd"})
            ray.kill(actor)
            return
        time.sleep(2)
    
    actor_id = _get_actor_id(actor)
    node_ip = ray.get(actor.node_ip.remote())
    update_mpdata_info(task_instance.task_id, DATA_TYPE_CMD, status=RUNNING, add_running_actor_id=actor_id, cmd_actor_id=actor_id, extra_infos={"node_ip": node_ip})
    cmd_result = ray.get(actor.start.remote(cmd))
    if not cmd_result:
        error_log = get_actor_log({"actor_id": actor_id, "length": 100, "log_type": "err"})
        update_mpdata_info(task_instance.task_id, DATA_TYPE_CMD, status=ERROR, 
                        remove_running_actor_id=actor_id, extra_infos={"error_message": "cmd执行异常退出", "error_actor_id": actor_id,  "error_actor_id_type": "cmd", "error_log": error_log})
    else:
        update_mpdata_info(task_instance.task_id, DATA_TYPE_CMD, status=SUCCESS, remove_running_actor_id=actor_id, extra_infos={"cmd_result": cmd_result})
    ray.shutdown()
