import asyncio
import os
import shutil
import signal
from db.rds.busi_db_operation import cleanup_old_records, get_all_busi_instances
from db.rds.models.busi_instance_model import BUSI_TYPE_CMD, BusiInstance, BUSI_TYPE_JOB, BUSI_TYPE_SERVICE
from jobs.base_job import BaseJob, JOB_STATUS_RUNNING
from jobs.v1.base_job import BaseJob as BaseJobV1
from services.service import SERVICE_RUNNING
from exector.job_exector import exec_job
from scheduler.common import sigchld_handler
from exector.service_exector import start_service_backend
from utils.ray_resource_monitor import get_ray_resource_info, stop_ray_monitor
from utils.common import is_alpha, is_product
from utils.logger import logger
from utils.file import read_json_file
from manager.resource_manager import register_resource, update_resource
from manager.job_manager import start_job_manager_polling
from manager.periodic_task_manager import start_periodic_task_manager, stop_periodic_task_manager

# 配置重放的业务类型
busi_types_to_replay = [BUSI_TYPE_SERVICE]


async def init_auto_infer_task_service(app, is_aplpha=False) -> list[asyncio.Task]:
    tasks = [asyncio.create_task(periodic_ray_fetch()),
            asyncio.create_task(replay())]
    await register_job_resources()
    start_job_manager_polling()
    start_periodic_task_manager()
    delete_service_tmp_conf()
    cleanup_old_records(days=30) # 删除30天前的数据
    return tasks

async def replay():
    all_instances : list[BusiInstance] = get_all_busi_instances()
    for instance in all_instances:
        if instance.busi_type not in busi_types_to_replay: # TODO当前仅重放服务
            continue
        try:
            if instance.busi_type == BUSI_TYPE_JOB and instance.busi_status == JOB_STATUS_RUNNING:
                #FIXME: 不可重放v1 job
                instance = BaseJob.replay(instance.busi_instance)
                await exec_job(instance)
            elif instance.busi_type == BUSI_TYPE_SERVICE and instance.busi_status == SERVICE_RUNNING:
                await start_service_backend({"replay": True, "service_json": instance.busi_instance})

        except Exception as e:
            logger.error(f"replay error: {e}")

def delete_service_tmp_conf():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    tmp_conf_path = os.path.join(script_dir, "services", "nlp_infer_api", "tmp_conf")
    if os.path.exists(tmp_conf_path):
        shutil.rmtree(tmp_conf_path)

async def register_job_resources():
    # register repo resource
    repo_resources = read_json_file('/home/homework/global_conf/repo_resources.json')
    if repo_resources:
        repo_dirs = repo_resources.get("online", {})
        if is_alpha():
            repo_dirs = repo_resources.get("alpha", {})
        if is_product():
            repo_dirs = repo_resources.get("product", {})

        await register_resource("repo_dirs", repo_dirs)


async def periodic_ray_fetch():
    while True:
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, lambda: get_ray_resource_info(source='manual'))
        if result and 'error' not in result:
            # new_total_gpus格式，注意两个格式不同，local模式必须指定集群，但online一定不会指定集群: 
            # online {'online': {gpu_type: {cluster: {ip: count}}}}
            # local {'local': {cluster: {gpu_type: {ip: count}}}}
            new_total_gpus = {}
            gpu_5090s = {} # 由于卡有优先级，非指定优先使用4090，后5090，因此后面添加进总数据里; TODO 这里可以优化
            for ip, resources in result.items():
                pod_type = resources.get('online', 'local')
                gpu_type = resources.get('gpu_type', {})
                cluster = resources.get('cluster', None)
                assert gpu_type and len(gpu_type) == 1
                assert cluster is not None
                if pod_type == 'local':
                    new_total_gpus.setdefault('local', {}).setdefault(cluster, {}).setdefault(next(iter(gpu_type)), {})[ip] = int(next(iter(gpu_type.values())))
                elif pod_type == 'online':
                    if 'gpu_5090' in gpu_type:
                        gpu_5090s.setdefault('online', {}).setdefault(next(iter(gpu_type)), {}).setdefault(cluster, {})[ip] = int(next(iter(gpu_type.values())))
                    else:
                        new_total_gpus.setdefault('online', {}).setdefault(next(iter(gpu_type)), {}).setdefault(cluster, {})[ip] = int(next(iter(gpu_type.values())))
            new_total_gpus.update(gpu_5090s)

            # 同步更新GPU总量
            await update_resource("gpu", new_total_gpus)
        await asyncio.sleep(300)  # 每300秒更新一次


def terminated_handler(signum, frame):
    stop_ray_monitor()
    stop_periodic_task_manager()
    # TODO 运行的job停止运行

def setup_signal_handlers():
    signal.signal(signal.SIGCHLD, sigchld_handler)
    signal.signal(signal.SIGTERM, terminated_handler)
    signal.signal(signal.SIGINT, terminated_handler)
