import ray
import multiprocessing
from ray.util.state import get_actor as ray_get_actor
import signal
from db.rds.models.busi_instance_model import BUSI_TYPE_JOB, BUSI_TYPE_SERVICE, BUSI_TYPE_CMD
from mpcomm.common import DATA_TYPE_SERVICE, DATA_TYPE_CMD, STOPPED
from jobs.local_job_operator import remove_local_job
from mpcomm.operator import update_mpdata_info, remove_mpdata

active_processes = {}

def multiprocessing_common(target_func, params_list):
    process = multiprocessing.Process(target=target_func, args=params_list, daemon=True)
    process.start()
    return process

def save_process_info(busi_type, busi_id, process):
    process_info = {
        'busi_type': busi_type,
        'busi_id': busi_id,
        'process_obj': process
    }
    active_processes[process.pid] = process_info
    
def sigchld_handler(signum, frame):
    try:
        for pid, process_info in list(active_processes.items()):
            process_obj = process_info['process_obj']
            busi_type = process_info['busi_type']
            busi_id = process_info['busi_id']
            if not process_obj.is_alive():
                exitcode = process_obj.exitcode
                if exitcode == -9:
                    process_obj.join(timeout=0)
                    if busi_type == BUSI_TYPE_SERVICE:
                        cleanup_service_process(busi_id)
                    elif busi_type == BUSI_TYPE_JOB:
                        cleanup_job_process(busi_id)
                    elif busi_type == BUSI_TYPE_CMD:
                        cleanup_task_process(busi_id)

                del active_processes[pid]
                print(f"子进程 {pid} (类型: {busi_type}, id:{busi_id}) 已退出, 退出码: {exitcode}")
    except Exception as e:
        print(f"处理SIGCHLD信号时出错: {e}")

def cleanup_service_process(service_id):
    try:
        update_mpdata_info(service_id, DATA_TYPE_SERVICE, status=STOPPED)
    except Exception as e:
        print(f"清理服务进程 {service_id} 时出错: {e}")

def cleanup_job_process(job_id):
    try:
        remove_mpdata(job_id, DATA_TYPE_CMD)
        remove_local_job(job_id)
    except Exception as e:
        print(f"清理job进程 {job_id} 时出错: {e}")

def cleanup_task_process(task_id):
    try:
        print(f"清理task进程 {task_id}")
    except Exception as e:
        print(f"清理task进程 {task_id} 时出错: {e}")

# from ray.util.state.custom_types import ACTOR_STATUS
ACTOR_STATUS = [
    "DEPENDENCIES_UNREADY",
    "PENDING_CREATION",
    "ALIVE",
    "RESTARTING",
    "DEAD",
]

def _check_actor_alive(actor: ray.actor.ActorHandle):
    if actor is None:
        return False
    actor_id = actor._actor_id.hex()
    actor_status = ray_get_actor(actor_id)
    if actor_status.state in ["PENDING_CREATION", "DEPENDENCIES_UNREADY", "DEAD"]:
        return False
    return True

def _get_actor_id(actor: ray.actor.ActorHandle):
    if actor is None:
        return ""
    return actor._actor_id.hex()