
import itertools
import copy
import os
from jobs.base_job import BaseJob
from utils.file import read_json_file
from utils.resources import get_task_basic_resources
from tasks.benchmark.params_processor import process_params2cmd
from jobs.base_job import JOB_STATUS_FAILED
from mpcomm.common import RESOURCE_TYPE_SAME_IP
from utils.http_convert import add_http_prefix


tmp_result_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results/benchmark/tmp")

class OfflineMultiturnBenchmarkJob(BaseJob):
    def __init__(self, params_body):
        super().__init__()
        self.params_body = params_body
        self.service_params = {}
        self.task_params = {}
        self.task_service_relation = {}
        self.all_cmd_nums = 0
        self.all_service_nums = 0
        self.user_tag = params_body.get("user-tag", "")
        self.notify_params = {}
        self.cmd_resource_type = RESOURCE_TYPE_SAME_IP


    # multi-turn单词只支持一个service和多个task
    async def prepare_params(self):
        self.prepare_notify_params()
        if not os.path.exists(tmp_result_dir):
            os.makedirs(tmp_result_dir)
        service_params = self.params_body.get("service-params", None)
        if service_params is None:
            raise Exception("service-params is required")
        self.service_params[-1] = service_params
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
                    task_configs.append(task_config_new)
            self.task_params[idx] = task_configs
            # 只有一个服务
            self.task_service_relation[idx] = -1

    def create_job_services(self):
        self.all_service_nums = len(self.service_params)
        return self.service_params

    def create_job_cmds(self)->dict[int, list[str]]:
        cmds = {}
        for k, params in self.task_params.items():
            service_idx = self.task_service_relation[k]
            if cmds.get(service_idx, None) is None:
                cmds[service_idx] = []
            for param in params:
                cmd = process_params2cmd(param)
                cmds[service_idx].append(cmd)
                self.all_cmd_nums += 1
        return cmds
    
    def replace_cmd_placeholder(self, substitutions: dict[str, any], cmds: list[list[str]]):
        ## 约定，如果使用service所在的ip和port，那么可以使用占位符在cmd中占位，在执行时，调用该方法占位，目前占位符有api_ip,api_port,worker_ip,worker_port
        for k, v in substitutions.items():
            for cmd in cmds:
                for idx, c in enumerate(cmd):
                    if isinstance(c, str):
                        c = c.replace("{"+k+"}", f"{v}")
                    cmd[idx] = c
        return cmds

    def get_extra_params(self):
        if self.params_body.get("resources", None) is None:
            self.params_body["resources"] = {}
        # multi benchmark和benchmark基础资源相同
        self.params_body["resources"] = self.params_body["resources"] | get_task_basic_resources("benchmark")
        self.params_body["cmd-num-gpus"] = self.params_body.get('num-gpus', 0)
        if self.cmd_resource_type == RESOURCE_TYPE_SAME_IP and self.cmd_last_node_ip is not None:
            self.params_body["resources"]["node_ip"] = self.cmd_last_node_ip
        return self.params_body
    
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
    
    def generate_result(self):
        result_dict = {} ## 结构为 service_info + task_info
        for task_idx, v in self.task_service_relation.items():
            task_list = self.task_params[task_idx]
            for task_idx, task in enumerate(task_list):
                one_res = read_json_file(task["custom-output-file"])
                if one_res is None:
                    one_res = {}
                os.remove(task["custom-output-file"])
                result_dict[f"service{v}_task{task_idx}"] = \
                    {"task-params": task, "service-params": self.service_params[v], "result": one_res}
        return result_dict
