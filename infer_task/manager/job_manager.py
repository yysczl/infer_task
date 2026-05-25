import time
import asyncio
from collections import deque
from typing import Dict, Any, List
from utils.logger import logger
from jobs.local_job_operator import get_local_job_by_id, remove_local_job, get_local_jobs_by_user_tag
from db.rds.models.busi_instance_model import BUSI_TYPE_JOB
from db.rds.busi_db_operation import delete_busi_instance
from scheduler.node_scheduler import schedule_node
from manager.async_process_manager import AsyncProcessManager
from jobs.v1.base_job import BaseJob
from manager.resource_manager import acquire_resource, release_resource, acquire_resources_batch, release_resources_batch, check_resource_request


class JobManager:
    _instance = None
    _initialized = False
    
    POLLING_INTERVAL = 5
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if JobManager._initialized:
            return
        
        self._lock = asyncio.Lock()
        
        # 等待队列（每个元素是 (job, future)）
        self._waiting_queue: deque = deque()
        
        # 运行中的job_id列表
        self._running_jobs: List[str] = []
        
        # 轮询队列任务
        self._polling_task = None
        
        JobManager._initialized = True
    
    def start_polling(self):
        if self._polling_task is None:
            self._polling_task = asyncio.create_task(self._polling_loop())
    
    async def _polling_loop(self):
        while True:
            try:
                await asyncio.sleep(self.POLLING_INTERVAL)
                await self._process_waiting_queue()
            except asyncio.CancelledError:
                logger.info("JobManager polling task cancelled")
                break
            except Exception as e:
                logger.error(f"Error in polling loop: {e}")

    async def _pre_process_job_params(self, job: BaseJob) -> bool:
        try:
            job.pre_process()
            await check_resource_request(job.get_job_resource_params())
            return True
        except Exception as e:
            job.failed_and_save(str(e))
            return False

    async def _add_job_to_queue(self, job: BaseJob):
        async with self._lock:
            future = asyncio.Future()
            self._waiting_queue.append((job, future))
        job.pending_and_save()

    async def submit_job(self, job):
        success = await self._pre_process_job_params(job)
        if not success:
            return
        await self._add_job_to_queue(job)
        await self._process_waiting_queue()

    async def _acquire_job_resources(self, job: BaseJob) -> bool:
        try:
            resource_params = job.get_job_resource_params()
            allocated_resources = await acquire_resources_batch(resource_params)
            if allocated_resources is None:
                return False
            job.update_allocated_resource_and_params(allocated_resources)
            return True
        except Exception as e:
            logger.error(f"job {job.job_id} Failed to acquire resources: {e}")
            raise
    
    async def _release_job_resources(self, job: BaseJob):
        allocated_resources = job.get_job_allocated_resource()
        await release_resources_batch(allocated_resources)
        job.clear_allocated_resouce()

    async def _process_waiting_queue(self):
        jobs_to_execute = []
        jobs_to_fail = []
        
        async with self._lock:
            if len(self._waiting_queue) == 0:
                return
            
            # FIFO处理：只有队首的job能被执行
            while len(self._waiting_queue) > 0:
                job, _ = self._waiting_queue[0]
                
                try:
                    success = await self._acquire_job_resources(job)
                    if not success:
                        # 资源不足
                        if len(self._running_jobs) == 0:
                            logger.error(f"Job {job.job_id} failed due to insufficient resources and no running jobs")
                            self._waiting_queue.popleft()
                            jobs_to_fail.append((job, "Insufficient resources and no running jobs"))
                            continue
                        logger.info(f"Job {job.job_id} waiting for resources")
                        break
                    self._waiting_queue.popleft()
                    self._running_jobs.append(job.job_id)
                    jobs_to_execute.append(job)
                    logger.info(f"Job {job.job_id} dequeued and resources acquired")
                except Exception as e:
                    # 获取资源出错
                    logger.error(f"Job {job.job_id} failed to acquire resources due to error: {e}")
                    self._waiting_queue.popleft()
                    jobs_to_fail.append((job, str(e)))
        
        # 在锁外处理失败的job
        for job, err_msg in jobs_to_fail:
            job.failed_and_save(err_msg)
        
        # 在锁外启动job执行
        for job in jobs_to_execute:
            asyncio.create_task(self._execute_job_wrapper(job))

    async def _execute_job_wrapper(self, job: BaseJob):
        job_id = job.job_id
        try:
            await self._exec_job(job)
        except Exception as e:
            logger.error(f"Job {job_id} execution failed: {e}")
        finally:
            # 释放job的资源
            if job.allocated_resource:
                await self._release_job_resources(job)

            async with self._lock:
                self._running_jobs.remove(job_id)
            
            # 触发队列重新检查
            await self._process_waiting_queue()

    async def _exec_job(self, job: BaseJob):
        results = {}
        success = job.build_job()
        if not success:
            logger.error(f"Job build failed: {job.job_id}")
            return job.results
        
        async with AsyncProcessManager(job.pipelines_len()) as process_manager:
            try:
                logger.info(f"Job started: {job.job_id}")

                while job.is_running():
                    if job.is_canceled():
                        logger.info(f"Job canceled: {job.job_id}")
                        break
                    
                    runnable_nodes = job.get_runnable_nodes()
                    for node in runnable_nodes:
                        job.set_pipeline_running(node.node_id)
                        # 更新node: 调用node_fn更新cmds_ctx
                        job.update_node_params(node)
                        process_manager.submit_task(schedule_node, node, job.get_result_writer(node))
                    
                    # 死锁检测：runnable_nodes为空且没有pending任务
                    if not runnable_nodes and not process_manager.has_pending():
                        logger.warning(f"Job deadlock detected: {job.job_id}")
                        raise RuntimeError(f"Job deadlock detected: {job.job_id}, no runnable nodes and no pending tasks")
                    
                    while process_manager.has_pending():
                        if job.is_canceled():
                            logger.info(f"Job canceled: {job.job_id}")
                            break
                        node_result = await process_manager.get_completed_with_timeout(timeout=0)
                        if not node_result:
                            await asyncio.sleep(2)
                            continue
                        else:
                            node_id = node_result.node_id
                            # 更新node状态
                            await job.update(node_id, node_result)
                            
                            # 释放node的资源
                            await self._release_node_resources(job, node_id)
                            # job 更新成员变量: placeholder -> 实际值
                            job.update_placeholder(node_result)
                            logger.info(f"Job one node completed: {node_id}")
                            break
                
            except Exception as e:
                job.set_failed()
                logger.error(f"Job failed: {job.job_id}, error: {str(e)}")
            
            finally:
                results = job.post_process_job()
        
        logger.info(f"Job completed: {job.job_id}")
        return results

    async def _release_node_resources(self, job: BaseJob, node_id: str):
        try:
            parts = node_id.rsplit('_', 2)
            pipeline_index = int(parts[1])
            node_index = int(parts[2])
            pipeline = job.pipelines[pipeline_index]
            node = pipeline.nodes[node_index]
            
            if node.params_ctx and node.params_ctx.resource_ctx:
                for resource in node.params_ctx.resource_ctx:
                    try:
                        await release_resource(resource)
                    except Exception as e:
                        logger.error(f"Failed to release node resource: node_id={node_id}, resource_id={resource.id}, error: {e}")
                        continue
                
                node.params_ctx.resource_ctx = []
                
        except Exception as e:
            logger.error(f"Error in _release_node_resources: node_id={node_id}, error: {e}")
    
    async def remove_job_from_queue(self, job_id: str) -> bool:
        async with self._lock:
            for i, (job, future) in enumerate(self._waiting_queue):
                if job.job_id == job_id:
                    del self._waiting_queue[i]
                    if not future.done():
                        future.cancel()
                    return True
        
        return False

    def get_jobs_by_user_tag(self, user_tag: str) -> Dict[str, Any]:
        jobs = get_local_jobs_by_user_tag(user_tag)
        jobs_data = []
        current_time = time.time()
        
        for job in jobs:
            if not job.job_id.endswith("#v1"):
                continue
            elapsed_seconds = current_time - job.create_time if job.elapsed_seconds == 0 else job.elapsed_seconds
            error_actors = []
            hours = int(elapsed_seconds // 3600)
            minutes = int((elapsed_seconds % 3600) // 60)
            seconds = int(elapsed_seconds % 60)
            elapsed_time = f"{hours}小时{minutes}分钟{seconds}秒" if hours > 0 else f"{minutes}分钟{seconds}秒"
            node_process = int(job.completed_node_nums / job.all_node_nums * 100) if job.all_node_nums > 0 else 0
            
            job_data = {
                'job_id': job.job_id,
                'job_type': job.__class__.__name__,
                'status': job.status,
                'elapsed_time': elapsed_time,
                'cmd_process': node_process,
                'service_process': 100,
                "results": job.results.get("results", {}),
                "error_actors": error_actors
            }
            jobs_data.append(job_data)
        
        return {"status": "success", "result": jobs_data}
    
    async def remove_job_by_id(self, job_id: str) -> Dict[str, str]:
        job = get_local_job_by_id(job_id)
        if job is None:
            return {"status": "success", "message": "can not find Job"}
        
        remove_local_job(job_id)
        delete_busi_instance(job_id, BUSI_TYPE_JOB)
        return {"status": "success", "message": "remove job success"}
    
    async def cancel_job_by_id(self, job_id: str) -> Dict[str, str]:
        job = get_local_job_by_id(job_id)
        if job is None:
            return {"status": "success", "message": "can not find Job"}
        
        # 从等待队列中移除job
        if job.is_pending():
            await self.remove_job_from_queue(job_id)
        
        job.set_canceled()
        await asyncio.sleep(3)
        remove_local_job(job_id)
        delete_busi_instance(job_id, BUSI_TYPE_JOB)
        return {"status": "success", "message": "cancel Job success!"}
    
    #TODO del error_actors, logs
    async def get_job_error_logs(self, job_id: str, error_actors: List = None) -> Dict[str, Any]:
        logs = {"api": "", "worker": "", "cmd": ""}
        job = get_local_job_by_id(job_id)
        if job is None:
            return {"status": "error", "message": "can not find Job"}
        
        err_msg = job.results.get("err_msg", "")
        logs["cmd"] = f"{err_msg}".strip()
        return {"status": "success", "result": logs}
    
    async def get_status(self) -> Dict[str, Any]:
        return {
            'waiting_jobs_count': len(self._waiting_queue),
            'running_jobs_count': len(self._running_jobs)
        }


_job_manager = JobManager()


async def submit_job_to_queue(job) -> str:
    return await _job_manager.submit_job(job)


async def remove_job_from_queue(job_id: str) -> bool:
    return await _job_manager.remove_job_from_queue(job_id)


async def get_job_queue_status() -> Dict[str, Any]:
    return await _job_manager.get_status()


def get_jobs_by_user_tag(user_tag: str) -> Dict[str, Any]:
    return _job_manager.get_jobs_by_user_tag(user_tag)


async def remove_job_by_id(job_id: str) -> Dict[str, str]:
    return await _job_manager.remove_job_by_id(job_id)


async def cancel_job_by_id(job_id: str) -> Dict[str, str]:
    return await _job_manager.cancel_job_by_id(job_id)


async def get_job_error_logs(job_id: str, error_actors: List = None) -> Dict[str, Any]:
    return await _job_manager.get_job_error_logs(job_id, error_actors)


def start_job_manager_polling():
    _job_manager.start_polling()
