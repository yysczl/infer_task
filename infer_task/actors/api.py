import ray
import os
import time
import signal
import subprocess
import yaml
from actors.base import BaseActor
from utils.connect import find_available_port, get_pid_by_port
from utils.param import serialize_params_to_args
from utils.decorator import try_hold_placement_group, release_placement_group
from utils.http_convert import add_http_prefix

@ray.remote
class InferAPIActor(BaseActor):
    def __init__(self, api_id: str, params: dict[str:any], resources):
        super().__init__(resources)
        self.api_id = api_id
        self.params = params
        self.resources = resources
        self.proce = None
        self.api_config_file = None
    
    @try_hold_placement_group
    def start(self):
        # 从params中获得worker的资源数据，主要是ip：port，由schedule写入
        # 需要启动一个进程开启api
        self.set_port(find_available_port(self.params['port']))
        if self.port() <= 0:
            print("Unavailable Port, Abort")
            return
        with open(os.path.abspath("./services/nlp_infer_api/conf/auto_infer_server.yaml"), 'r', encoding='utf-8') as file:
            api_config = yaml.safe_load(file)
            api_config['server']['openai']['worker_address'] = add_http_prefix(f"{self.params['worker-host']}:{self.params['worker-port']}")
            api_config['host'] = self.node_ip()
            api_config['port'] = self.port()
        self.api_config_file = os.path.join(os.path.abspath("./services/nlp_infer_api/tmp_conf"), f"api_{self.api_id}")
        os.makedirs(os.path.dirname(self.api_config_file), exist_ok=True)
        with open(self.api_config_file, 'w', encoding='utf-8') as f:
            yaml.dump(api_config, f, allow_unicode=True, sort_keys=False)
        script_path = os.path.abspath("./services/nlp_infer_api/start.sh")
        replace_start_file = False
        fastchat_dir = None
        for k, v in self.params.get('model-env', {}).items():
            if k == 'PYTHONPATH':
                self.env[k] = f"{v}:{self.env[k]}"
                py_paths = v.split(":")
                for py_path in py_paths:
                    fastchat_dir = os.path.join(py_path, "fastchat")
                    # 如果添加的路径下有fastchat，使用该文件作为启动目录，如果有多个符合要求选择第一个
                    if os.path.exists(fastchat_dir) and os.path.isdir(fastchat_dir):
                        replace_start_file = True
                        break
            else:
                self.env[k] = f"{v}"
        self.env['API_PROMETHEUS_DIR'] = os.path.join('/tmp/prometheus_data', f"api_{self.api_id}")

        cmds = ["bash", script_path]
        if replace_start_file:
            cmds.append(f"{fastchat_dir}/serve/zlm_api_server.py")
        args = " ".join(serialize_params_to_args({"config-file": self.api_config_file}))
        cmds.append(args)
        self.proce = subprocess.Popen(
            cmds,
            env=self.env,
            text=True,
            start_new_session=True
        )
    
    @release_placement_group
    def stop(self):
        print("api resource recylcle")

        if self.api_config_file is not None and os.path.exists(self.api_config_file):
            os.remove(self.api_config_file)
        if self.proce is None:
            print("process does not start")
            return
        os.killpg(self.proce.pid, signal.SIGTERM)
        time.sleep(5)
        if (pid := get_pid_by_port(self.port())) > 0:
            os.kill(pid, signal.SIGKILL)
            time.sleep(1)

    def get_node_ip_port(self):
        return self.node_ip(), self.port()
    
    def is_process_alive(self):
        return self.proce.poll() is None