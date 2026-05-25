from typing import Tuple
import itertools
import copy
import os
from jobs.v1.base_job import BaseJob, JOB_STATUS_FAILED
from jobs.v1.models.node import ParamsCtx, BaseParam, ServiceParam
from utils.file import read_json_file
from utils.globals import global_config_origin
from utils.resources import get_task_basic_resources
from tasks.benchmark.params_processor import process_params2cmd
from services.v1.service import Service
from utils.logger import logger

class ResultWriter:
    def __init__(self, job_id: str, task_params: dict):
        self.job_id = job_id
        self.task_params = task_params
    
    def generate_result(self) -> dict:
        result_dic = {}
        
        for task_idx, task_list in self.task_params.items():
            for inner_idx, task in enumerate(task_list):
                if task.get("save-result", global_config_origin.default_benchmark_config['save-result']):
                    target_dir = task.get("result-dir", global_config_origin.default_benchmark_config['result-dir'])
                    if os.path.isdir(target_dir):
                        for filename in os.listdir(target_dir):
                            one_res = {}
                            if filename == f"{self.job_id}_{task_idx}_{inner_idx}.json":
                                file_path = os.path.join(target_dir, filename)
                                one_res = read_json_file(file_path)
                                if not isinstance(one_res, dict):
                                    raise ValueError("Expected a dictionary, but got {}".format(type(one_res)))
                                os.remove(file_path)
                                result_dic[f"task{task_idx}_subtask{inner_idx}"] = {
                                    "task-params": task, 
                                    "service-params": {}, 
                                    "result": one_res
                                }
                                break
                    else:
                        raise ValueError("Result dir is not Found!")
        return result_dic, None


class OfflineBenchmarkJob(BaseJob):
    def __init__(self, params_body):
        super().__init__()
        self.params_body = params_body
        self.user_tag = params_body.get("user-tag", "")
        self.notify_params = {}
        self.result_writer = None
        self.current_pipeline = None
        self.task_params = {}
        self.service = Service(params_body.get("service-params", None))

    def _prepare_resource_group(self):
        if self.service.cluster and self.service.num_gpus:
            resources_path = []
            if self.service.cluster == 'online':
                resources_path.append(self.service.cluster)
            else:
                resources_path.extend(['local', self.service.cluster])
            
            self.resource_params["gpu"] = ("gpu", resources_path, self.service.num_gpus)

    def pre_process(self):
        self.service.init_and_check_params()
        self._prepare_resource_group()

    def update_params_based_allocated_resources(self):
        gpu_infos = self.get_gpu_infos_from_allocated_resource()
        if gpu_infos:
            pod_type, gpu_type, cluster, ip = gpu_infos
            extra_worker_resources = {}
            # 更新分配的gpu资源
            extra_worker_resources[pod_type] = 1
            extra_worker_resources[gpu_type] = 1
            self.service.update_worker_resource(extra_worker_resources)


    def _service_ctx(self) -> Tuple[ServiceParam, ServiceParam]:
        worker_ctx, api_ctx = self.service.worker_api_ctx()
        return worker_ctx, api_ctx

    def _create_cmds_based_task_params(self) -> list:
        tasks = self.params_body.get("tasks", None)
        if tasks is None or not isinstance(tasks, list) or len(tasks) <= 0:
            raise Exception("unexcepted tasks params")

        for idx, task in enumerate(tasks):
            task_all_config = task.get("task-params", None)
            task_configs = []
            split_map = {}
            io_lens = [x for x in task_all_config.get("input-output-lens", "").strip().split(";") if x]
            ignore_k = []
            
            if len(io_lens) != 0:
                task_all_config.pop("input-output-lens", None)
                ignore_k = ['random-input-len', 'random-output-len']
                split_map['input-output-len'] = io_lens
            
            for k, v in task_all_config.items():
                if isinstance(v, str) and "@" in v and k not in ignore_k:
                    split_map[k] = [sub_v for sub_v in v.split("@")]
            
            if len(split_map) == 0 and len(io_lens) == 0:
                task_all_config['result-filename'] = f"{self.job_id}_{idx}_{0}.json"
                task_all_config['host'] = "{worker_ip}"
                task_all_config['port'] = "{worker_port}"
                task_configs.append(task_all_config)
            else:
                split_keys = list(split_map.keys())
                split_vals = [split_map[k] for k in split_keys]
                prod_union = itertools.product(*split_vals)
                
                for i, union in enumerate(prod_union):
                    task_config_new = copy.deepcopy(task_all_config)
                    for j, val in enumerate(union):
                        if split_keys[j] == 'input-output-len':
                            lens = val.split(",")
                            if len(lens) < 2:
                                raise Exception(f"unexcepted tasks params, val:{val}")
                            task_config_new['random-input-len'] = lens[0].strip()
                            task_config_new['random-output-len'] = lens[1].strip()
                        else:
                            task_config_new[split_keys[j]] = val
                    task_config_new['result-filename'] = f"{self.job_id}_{idx}_{i}.json"
                    task_config_new['host'] = "{worker_ip}"
                    task_config_new['port'] = "{worker_port}"
                    task_configs.append(task_config_new)
            
            self.task_params[idx] = task_configs
        
        cmds = []
        for _, params in self.task_params.items():
            for param in params:
                cmd = process_params2cmd(param)
                cmds.append(cmd)
        return cmds

    def _task_resources(self) -> dict:
        resources = self.params_body.get("resources", {})
        task_resources = resources | get_task_basic_resources("benchmark")
        return task_resources

    def _cmd_ctx(self) -> BaseParam:
        task_resources = self._task_resources()
        cmds = self._create_cmds_based_task_params()

        cmd_ctx = BaseParam(
            params=cmds,
            extra_resources=task_resources,
            num_gpus=0
        )
        return cmd_ctx

    def _node_params_ctx(self):
        worker_ctx, api_ctx = self._service_ctx()
        cmd_ctx = self._cmd_ctx()
        
        params_ctx = ParamsCtx(
            worker_ctx=worker_ctx,
            api_ctx=api_ctx,
            cmds_ctx=cmd_ctx
        )
        return params_ctx

    def set_current_pipeline_params(self):
        node_name = "benchmark_node"
        params_ctx = self._node_params_ctx()
        self.add_node_to_pipeline(self.current_pipeline, params_ctx, node_name)

    def build_pipelines(self):
        self.current_pipeline = self.create_pipeline()
        self.set_current_pipeline_params()
        
        self.result_writer = ResultWriter(self.job_id, self.task_params)
        self.prepare_notify_params()

    def prepare_notify_params(self):
        self.notify_params = self.params_body.get("notify-env", {})
        notify_type = self.notify_params.get("notify-type", None)
        robot_name = self.notify_params.get("robot-name", "default")
        self.generate_notifier(notify_type, robot_name)
    
    def notify_result(self):
        if self.status == JOB_STATUS_FAILED:
            msg = f"失败!!!{self.user_tag}用户offline benchmark JOB失败了, 请前去查看日志 !!!"
        else:
            msg = f"{self.user_tag}用户offline benchmark JOB完成，请前往页面查看"
        self.notify_params = self.notify_params | {"msg": msg}
        self.send_notify(self.notify_params)