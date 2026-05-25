from typing import Tuple
import itertools
import copy
import os
from jobs.v1.base_job import BaseJob, JOB_STATUS_FAILED
from jobs.v1.models.node import ParamsCtx, BaseParam, ServiceParam
from utils.file import read_json_file
from utils.resources import get_task_basic_resources
from tasks.benchmark.params_processor import process_params2cmd
from services.v1.service import Service
from utils.http_convert import add_http_prefix

tmp_result_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results/benchmark/tmp")

class ResultWriter:
    def __init__(self, job_id: str, task_params: dict):
        self.job_id = job_id
        self.task_params = task_params
    
    def generate_result(self):
        result_dict = {}
        for task_idx, task_list in self.task_params.items():
            for inner_idx, task in enumerate(task_list):
                one_res = read_json_file(task["custom-output-file"])
                if one_res is None:
                    one_res = {}
                os.remove(task["custom-output-file"])
                result_dict[f"task{task_idx}_subtask{inner_idx}"] = \
                    {"task-params": task, "service-params": {}, "result": one_res}
        return result_dict, None

class OfflineMultiturnBenchmarkJob(BaseJob):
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
        if not os.path.exists(tmp_result_dir):
            os.makedirs(tmp_result_dir)
        tasks = self.params_body.get("tasks", None)
        if tasks is None or not isinstance(tasks, list) or len(tasks) <= 0:
            raise Exception("unexcepted tasks params")
        for idx, task in enumerate(tasks):
            task_config = task.get("task-params", None)
            if (endpoint := task_config.get("endpoint", None)) and endpoint.endswith("/worker_generate_stream"):
                task_config['url'] = add_http_prefix("{worker_ip}:{worker_port}")
            else:
                task_config['url'] = add_http_prefix("{api_ip}:{api_port}")
            task_config['use-multi-turn'] = True
            split_map = {}
            task_configs = []
            for k, v in task_config.items():
                if isinstance(v, str) and "@" in v:
                    split_map[k] = []
                    for sub_v in v.split("@"):
                        split_map[k].append(sub_v)
            if len(split_map) == 0:
                task_config['custom-output-file'] = os.path.join(tmp_result_dir, f'{self.job_id}_{idx}_{0}.json')
                task_config['host'] = "{worker_ip}"
                task_config['port'] = "{worker_port}"
                task_configs.append(task_config)
            else:
                split_keys = list(split_map.keys())
                split_vals = []
                for i in range(len(split_keys)):
                    split_vals.append(split_map[split_keys[i]])
                prod_union = itertools.product(*split_vals)
                for i, union in enumerate(prod_union):
                    task_config_new = copy.deepcopy(task_config)
                    for j, val in enumerate(union):
                        task_config_new[split_keys[j]] = val
                    task_config_new['custom-output-file'] = \
                        os.path.join(tmp_result_dir, f'{self.job_id}_{idx}_{i}.json')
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
        node_name = "multi_turn_benchmark_node"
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
            msg = f"失败!!!{self.user_tag}用户offline multiturn benchmark JOB失败了, 请前去查看日志 !!!"
        else:
            msg = f"{self.user_tag}用户offline multiturn benchmark JOB完成，请前往页面查看"
        self.notify_params = self.notify_params | {"msg": msg}
        self.send_notify(self.notify_params)