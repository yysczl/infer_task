import asyncio
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from utils.logger import logger
from manager.daily_stats_processor import process_all_daily_stats
from db.rds.daily_stats_db_operation import get_weekly_aggregated_stats
from manager.job_manager import submit_job_to_queue
from jobs.offline_benchmark_job import OfflineBenchmarkJob  # TODO: v1
import copy
from notifier.notify_manager import NotifyManager


class DataProcessTask:
    # 每天执行stats处理的时间（17:00）
    DAILY_STATS_HOUR = 17
    DAILY_STATS_MINUTE = 0
    
    # 重试配置
    MAX_RETRIES = 2  # 最大重试次数
    RETRY_INTERVAL_HOURS = 1  # 重试间隔（小时）
    
    def __init__(self, notifier: NotifyManager):
        self._notifier = notifier
        self._retry_count = 0  # 当前重试次数
        self._failed_source_names: List[str] = []  # 记录失败的数据源名称，用于重试
        self._scheduler: Optional[AsyncIOScheduler] = None
    
    def set_scheduler(self, scheduler: AsyncIOScheduler):
        self._scheduler = scheduler
    
    def get_cron_trigger(self) -> CronTrigger:
        return CronTrigger(
            hour=self.DAILY_STATS_HOUR,
            minute=self.DAILY_STATS_MINUTE
        )
    
    def get_job_id(self) -> str:
        return 'daily_stats_job'
    
    def get_job_name(self) -> str:
        return '每日数据拉取任务'
    
    async def execute(self, is_retry: bool = False):
        # 如果是定时任务触发（非失败重试），重置重试计数器和失败列表
        if not is_retry:
            self._retry_count = 0
            self._failed_source_names = []
        
        success = False
        try:
            loop = asyncio.get_running_loop()
            
            # 重试时只处理失败的数据源，首次执行处理所有
            source_names = self._failed_source_names if (is_retry and self._failed_source_names) else None
            results = await loop.run_in_executor(None, lambda: process_all_daily_stats(source_names=source_names))
            
            # 提取失败的数据源
            failed_sources = [name for name, result in results.items() if not result]
            
            if not failed_sources:
                success = True
                self._retry_count = 0
                self._failed_source_names = []
                stats_str = ', '.join(f"{name}:{count}" for name, count in results.items())
                self._notifier.send({"msg": f"每日数据拉取任务完成, 数据统计：{stats_str}"})
            else:
                # 有数据源处理失败，更新失败列表
                success = False
                self._failed_source_names = failed_sources
                logger.error(f"每日 daily_stats 数据处理部分失败，失败的数据源: {failed_sources}")
                
        except Exception as e:
            logger.error(f"执行每日 stats 数据处理时发生异常: {e}")
            # 异常情况下，如果是首次执行，需要重试所有；如果是重试，保持原有失败列表
            if not is_retry:
                self._failed_source_names = []  # 清空，下次重试时会处理所有
        
        # 处理失败时的重试
        if not success:
            self._schedule_retry()
    
    async def manual_execute(self, date_str: str = None) -> Dict[str, str]:
        try:
            loop = asyncio.get_running_loop()
            results = await loop.run_in_executor(None, lambda: process_all_daily_stats(date_str=date_str))
            failed_sources = [name for name, result in results.items() if not result]
            if not failed_sources:
                stats_str = ', '.join(f"{name}:{count}" for name, count in results.items())
                return({"status": "success", "msg": f"手动拉取{date_str}数据完成, 数据统计：{stats_str}"})
            else:
                return({"status": "failed", "msg": f"手动拉取{date_str}数据失败，失败的数据源: {failed_sources}"})
        except Exception as e:
            logger.error(f"手动执行每日数据拉取任务时发生异常: {e}")
    
    def _schedule_retry(self):
        if self._scheduler is None:
            logger.error("DataProcessTask: 调度器未设置，无法安排重试任务")
            return
        
        if self._retry_count >= self.MAX_RETRIES:
            failed_msg = f"每日 daily_stats 数据处理已达到最大重试次数({self.MAX_RETRIES})，放弃重试。失败的数据源: {self._failed_source_names}"
            logger.error(failed_msg)
            self._notifier.send({"msg": failed_msg})
            return
        
        self._retry_count += 1
        retry_time = datetime.now() + timedelta(hours=self.RETRY_INTERVAL_HOURS)
        
        # 添加一次性重试任务
        retry_job_id = f'daily_stats_retry_{self._retry_count}'
        self._scheduler.add_job(
            func=self.execute,
            kwargs={'is_retry': True},
            trigger=DateTrigger(run_date=retry_time),
            id=retry_job_id,
            name=f'每日数据拉取重试任务(第{self._retry_count}次)',
            replace_existing=True
        )
        logger.info(f"已安排第 {self._retry_count} 次增量重试，执行时间: {retry_time}，待重试的数据源: {self._failed_source_names}")


class BenchmarkTask:
    # 每周执行benchmark的星期几（0=周一, 6=周日）
    WEEKLY_BENCHMARK_WEEKDAY = 6
    WEEKLY_BENCHMARK_HOUR = 0
    WEEKLY_BENCHMARK_MINUTE = 0
    
    # Benchmark Job 默认配置模板
    DEFAULT_CONFIG = {
        "job-type": "offline_benchmark",
        "service-params": {
            "use-custom-worker": False,
            "start-worker": True,
            "vllm-worker": {
                "model-env": {
                    "VLLM_ATTENTION_BACKEND": "XFORMERS",
                    "VLLM_ENGINE_ITERATION_TIMEOUT_S": 90
                },
                "model-path": "/nfs-znzt-sfgc-alibj/yangshuyi/job_test/zrole_model/pytorch_model",
                "port": None,
                "cluster": "ali",
                "num-gpus": 1,
                "multi-token-steps": 5,
                "gpu-memory-utilization": 0.85,
                "max-num-seqs": 128,
                "max-model-len": 4096,
                "no-register": True,
                "kv-cache-dtype": "auto",
                "disable-sliding-window": True,
                "served-model-name": "znzt_llm"
            },
            "start-api": True,
            "vllm-api": {
                "port": None
            },
            "api-env": {},
            "worker-resources": {}
        },
        "tasks": [{
            "task-params": {
                "host": "127.0.0.1",
                "backend": "vllm-worker",
                "endpoint": "/worker_generate_stream",
                "dataset-name": "random",
                "dataset-path": "random",
                "model": "/nfs-znzt-sfgc-alibj/yangshuyi/job_test/zrole_model/pytorch_model",
                "tokenizer": "/nfs-znzt-sfgc-alibj/yangshuyi/job_test/zrole_model/pytorch_model",
                "max-concurrency": "24",
                "num-prompts": "100",
                "random-input-len": "2000",
                "random-output-len": "45",
                "goodput": "ttft:2500 tpot:50",
                "ignore-eos": True
            }
        }],
        "user-tag": "auto_benchmark",
        "notify-env": {}
    }
    
    def __init__(self):
        pass
    
    def get_cron_trigger(self) -> CronTrigger:
        return CronTrigger(
            day_of_week=self.WEEKLY_BENCHMARK_WEEKDAY,
            hour=self.WEEKLY_BENCHMARK_HOUR,
            minute=self.WEEKLY_BENCHMARK_MINUTE
        )
    
    def get_job_id(self) -> str:
        return 'weekly_benchmark_job'
    
    def get_job_name(self) -> str:
        return '每周benchmark任务'
    
    async def execute(self):
        try:
            loop = asyncio.get_running_loop()
            # 从数据库获取一周的聚合统计数据
            stats_list = await loop.run_in_executor(None, get_weekly_aggregated_stats, 7)
            if not stats_list:
                logger.warning("没有获取到统计数据，跳过 benchmark job")
                return
            
            # 为每条统计数据创建一个 benchmark job
            # TODO：只获取stats_list中的前1条数据
            stats_list = stats_list[:1]
            for stats in stats_list:
                try:
                    job_params = self._build_job_params(stats)
                    job = OfflineBenchmarkJob(job_params)
                    await submit_job_to_queue(job)
                    logger.info(f"已提交 benchmark job: app_id={stats['app_id']}, "
                               f"user_scenario={stats['user_scenario']}, "
                               f"serv_model={stats['serv_model']}, "
                               f"serv_worker={stats['serv_worker']}")
                except Exception as e:
                    logger.error(f"创建 benchmark job 失败: {e}, stats={stats}")
                    continue
            logger.info("每周 benchmark job 提交完成")
        except Exception as e:
            logger.error(f"执行每周 benchmark job 时发生异常: {e}")
    
    def _build_job_params(self, stats: Dict[str, Any]) -> Dict[str, Any]:
        job_params = copy.deepcopy(self.DEFAULT_CONFIG)
        
        input_len = int(stats.get('avg_prompt_tokens_len', 2000))
        output_len = int(stats.get('avg_output_tokens_len', 45))
        
        # 更新 task-params 中的 random-input-len 和 random-output-len
        job_params["tasks"][0]["task-params"]["random-input-len"] = str(input_len)
        job_params["tasks"][0]["task-params"]["random-output-len"] = str(output_len)
        
        job_params["user-tag"] = f"auto_benchmark_{stats['app_id']}_{stats['serv_worker']}"
        
        return job_params


class PeriodicTaskManger:
    _instance = None
    _initialized = False
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if PeriodicTaskManger._initialized:
            return
        
        self._scheduler: AsyncIOScheduler = AsyncIOScheduler()
        self._running = False
        
        self._notifier = NotifyManager("dingding_webhook", "default")
        
        # 初始化各个任务
        self._data_process_task = DataProcessTask(self._notifier)
        self._benchmark_task = BenchmarkTask()
        
        PeriodicTaskManger._initialized = True
    
    def start(self):
        if self._running:
            logger.warning("PeriodicTaskManger 已经在运行中")
            return
                
        # 设置调度器引用给需要的任务类
        self._data_process_task.set_scheduler(self._scheduler)
        
        # 添加每日数据处理任务（每天 10:30 执行）
        self._scheduler.add_job(
            func=self._data_process_task.execute,
            trigger=self._data_process_task.get_cron_trigger(),
            id=self._data_process_task.get_job_id(),
            name=self._data_process_task.get_job_name(),
            replace_existing=True
        )
        
        # TODO: 添加每周benchmark任务（每周日 00:00 执行）
        # self._scheduler.add_job(
        #     func=self._benchmark_task.execute,
        #     trigger=self._benchmark_task.get_cron_trigger(),
        #     id=self._benchmark_task.get_job_id(),
        #     name=self._benchmark_task.get_job_name(),
        #     replace_existing=True
        # )
        
        self._scheduler.start()
        self._running = True
        
        for job in self._scheduler.get_jobs():
            logger.info(f"任务 [{job.name}] 下次执行时间: {job.next_run_time}")
        
        logger.info("PeriodicTaskManger 定时任务已启动")
    
    def stop(self):
        if self._scheduler:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
        
        self._running = False
        logger.info("PeriodicTaskManger 定时任务已停止")
    
    @property
    def data_process_task(self) -> DataProcessTask:
        return self._data_process_task
    
    @property
    def benchmark_task(self) -> BenchmarkTask:
        return self._benchmark_task


_periodic_task_manager = PeriodicTaskManger()


def start_periodic_task_manager():
    _periodic_task_manager.start()


def stop_periodic_task_manager():
    _periodic_task_manager.stop()


# 手动测试
async def trigger_daily_stats_manually(date_str: str = None) -> Dict[str, str]:
    return await _periodic_task_manager.data_process_task.manual_execute(date_str=date_str)


async def trigger_weekly_benchmark_manually():
    await _periodic_task_manager.benchmark_task.execute()
