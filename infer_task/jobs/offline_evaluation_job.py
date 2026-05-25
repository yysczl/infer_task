import itertools
import copy
import os
from utils.file import read_json_file
from utils.param import serialize_params_to_args
from jobs.base_job import BaseJob
from utils.globals import global_config_origin
from utils.resources import get_task_basic_resources
from utils.printer import print_stderr
from jobs.base_job import JOB_STATUS_FAILED
from mpcomm.common import RESOURCE_TYPE_SAME_IP
from utils.http_convert import add_http_prefix

class OfflineEvaluationJob(BaseJob):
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
    
    async def prepare_params(self):
        self.prepare_notify_params()
        global_config = self.params_body.get("service-params", None)
        if global_config is not None:
            self.service_params[-1] = global_config
        tasks = self.params_body.get("tasks", None)
        if tasks is None or not isinstance(tasks, list) or len(tasks) <= 0:
            raise Exception("unexcepted tasks params")
        for idx, task in enumerate(tasks):
            task_all_config = task.get("task-params", None)
            task_configs = []
            split_map = {}
            for k, v in task_all_config.items():
                if isinstance(v, str) and "@" in v:
                    split_map[k] = []
                    for sub_v in v.split("@"):
                        split_map[k].append(sub_v)
            if len(split_map) == 0:
                task_configs.append(task_all_config)
            else:
                split_keys = list(split_map.keys())
                split_vals = []
                for i in range(len(split_keys)):
                    split_vals.append(split_map[split_keys[i]])
                prod_union = itertools.product(*split_vals)
                for i, union in enumerate(prod_union):
                    task_config_new = copy.deepcopy(task_all_config)
                    for j, val in enumerate(union):
                        task_config_new[split_keys[j]] = val
                    task_configs.append(task_config_new)
            self.task_params[idx] = task_configs

            if (config := task.get("service-params", None)) is not None:
                self.service_params[idx] = config
                self.task_service_relation[idx] = idx
            else:
                self.task_service_relation[idx] = -1
    def create_job_services(self):
        self.all_service_nums = len(self.service_params)
        return self.service_params

    def create_job_cmds(self)->dict[int, list[str]]:
        cmds = {}
        ## TODO 后续提供用户使用local和vllm两种选择，合并两种上线任务和单纯eval的处理
        for task_idx, params in self.task_params.items():
            service_idx = self.task_service_relation[task_idx]
            if cmds.get(service_idx, None) is None:
                cmds[service_idx] = []
            for inner_idx, param in enumerate(params):
                eval_config = copy.deepcopy(global_config_origin.default_eval_config)
                for k, v in param.items():
                    if isinstance(v, dict):
                        for k1, v1 in v.items():
                            eval_config[k][k1] = v1
                    else:
                        eval_config[k] = v
        
                if eval_config.get('save-result', None):
                    eval_config['result-filename'] = f"{self.job_id}_{service_idx}_{task_idx}_{inner_idx}.json"
                eval_config['model_args']['base_url'] = add_http_prefix(f"{{api_ip}}:{{api_port}}{eval_config['endpoint']}")
                eval_config.pop('endpoint')
                eval_args = serialize_params_to_args(eval_config)
                arg = " ".join(eval_args)
                cmd = ['bash', "tasks/evaluation/evaluation.sh", arg]
                cmds[service_idx].append(cmd)
                self.all_cmd_nums += 1
        return cmds
    
    def replace_cmd_placeholder(self, substitutions: dict[str, any], cmds: list[list[str]]):
        ## 约定，如果使用service所在的ip和port，那么可以使用占位符在cmd中占位，在执行时，调用该方法占位，目前占位符有api_ip,api_port,worker_ip,worker_port
        print(substitutions)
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
        self.params_body["resources"] = self.params_body["resources"] | get_task_basic_resources("evaluation", extra_paths=["api"])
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
            msg = f"失败!!!{self.user_tag}用户offline evaluation JOB失败了, 请前去查看日志 !!!"
        else:
            msg = f"{self.user_tag}用户offline evaluation JOB完成，请前往页面查看"
        self.notify_params = self.notify_params | {"msg": msg}
        self.send_notify(self.notify_params)
    
    def generate_result(self):
        result_dic = {} ## 结构为 service_info + task_info
        for task_idx, sercive_idx in self.task_service_relation.items():
            task_list = self.task_params[task_idx]
            for inner_idx, task in enumerate(task_list):
                service = self.service_params[sercive_idx]
                if(task.get("save-result", global_config_origin.default_eval_config['save-result'])):
                    target_dir = task.get("result-dir", global_config_origin.default_eval_config['result-dir'])
                    if os.path.isdir(target_dir):
                        for filename in os.listdir(target_dir):
                            one_res = {}   # 一个任务对应的结果 
                            if(filename == f"{self.job_id}_{sercive_idx}_{task_idx}_{inner_idx}.json"):
                                file_path = os.path.join(target_dir, filename)
                                one_res = read_json_file(file_path)
                                if not isinstance(one_res, dict):
                                    print_stderr("Expected a dictionary, but got {}".format(type(one_res)))
                                    return
                                os.remove(file_path)
                                result_dic[f"service{sercive_idx}_task{task_idx}_subtask{inner_idx}"] = {"task-params": task, "service-params": service, "result": one_res}
                                break
                    else:
                        print_stderr("Result dir is not Found!")
                        return
                
        return result_dic

