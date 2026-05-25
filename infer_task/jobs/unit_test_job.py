import os
import copy
from datetime import datetime
from jobs.base_job import BaseJob
from utils.resources import get_task_basic_resources
from tasks.unittest.params_processor import process_params2cmd
from mpcomm.common import RESOURCE_TYPE_SAME_IP
from utils.http_convert import add_http_prefix

class UnitTestJob(BaseJob):
    def __init__(self, params_body):
        super().__init__()
        self.params_body = params_body
        self.service_params = {}
        self.base_unittest_params = {}
        self.gen_unittest_params = {}
        self.all_cmd_nums = 0
        self.all_service_nums = 0
        self.cmd_resource_type = RESOURCE_TYPE_SAME_IP
    
    async def prepare_params(self):
        self.prepare_notify_params()

        server_type = self.params_body.get("server-type", None)
        business = self.params_body.get("business", None)
        if server_type not in ["api", "worker"] or business not in ["all", "poly", "zrole", "zlm"]:
            raise Exception("Invalid server-type or business")
        
        self.base_unittest_params["server-type"] = server_type
        if business == "poly":
            self.base_unittest_params["business"] = "zrole"
        else:
            self.base_unittest_params["business"] = business
        self.base_unittest_params["result-file"] = self.params_body.get("result-file", None)
        if server_type == "api":
            self.base_unittest_params["server"] = add_http_prefix("{api_ip}:{api_port}")
        elif server_type == "worker":
            self.base_unittest_params["server"] = add_http_prefix("{worker_ip}:{worker_port}")

        service_params = self.params_body.get("service-params", None)
        if service_params is None:
            raise Exception("service-params is None")
        model_paths = service_params.get("model-paths", None)
        if model_paths is not None:
            service_params.pop("model-paths")
            for idx, model_path in enumerate(model_paths):
                config = copy.deepcopy(service_params)
                if config.get("start-worker", False) and config.get("vllm-worker", None) is not None:
                    config["vllm-worker"]['model-path'] = model_path
                self.service_params[idx] = config
        else:
            self.service_params[0] = service_params

    def create_job_services(self):
        self.all_service_nums = len(self.service_params)
        return self.service_params

    def create_job_cmds(self)->dict[int, list[str]]:
        cmds = {}
        for idx, params in self.service_params.items():
            task_config = copy.deepcopy(self.base_unittest_params)
            if task_config['result-file'] is None:
                current_dt = datetime.now().strftime("%Y%m%d-%H%M%S")
                file_name = f"{current_dt}_{idx}.txt"
                if (model_path := params.get("vllm-worker", {}).get("model-path", None)) is not None:
                    task_config['result-file'] = os.path.join(model_path, file_name)
                else:
                    task_config['result-file'] = os.path.join("/home/homework/result/unittest", file_name)
            cmds[idx] = [process_params2cmd(task_config)]
            self.all_cmd_nums += 1
            self.gen_unittest_params[idx] = task_config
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
        self.params_body["resources"] = self.params_body["resources"] | get_task_basic_resources("unittest")
        self.params_body["cmd-num-gpus"] = self.params_body.get('num-gpus', 0)
        if self.cmd_resource_type == RESOURCE_TYPE_SAME_IP and self.cmd_last_node_ip is not None:
            self.params_body["resources"]["node_ip"] = self.cmd_last_node_ip
        return self.params_body
    
    def prepare_notify_params(self):
        self.notify_params = self.params_body.get("notify-env", {})
        self.generate_notifier(self.notify_params.get("notify-type", None))
        
    def generate_result(self):
        # return
        idx = self.job_internal_status_kwargs.get("service_idx", None)
        if idx is None:
            return
        result_file = self.gen_unittest_params[idx]['result-file']
        content=""
        with open(result_file, "r", encoding='utf-8') as file:
            content = file.read()
        return content
