import ray
import os
import sys
import re
import time
import signal
import subprocess
from actors.base import BaseActor
from utils.connect import find_available_port, get_pid_by_port
from utils.param import serialize_params_to_args
from utils.decorator import try_hold_placement_group, release_placement_group
from utils.dockerfile_parser import get_docker_file_envs, convert_docker_envs_to_infer_params

@ray.remote
class InferWorkerActor(BaseActor):
    def __init__(self, work_id: str, params: dict[str:any], resources):
        super().__init__(resources)
        self.work_id = work_id
        self.params = params
        self.proce = None
    
    @try_hold_placement_group
    def start(self):
        self.set_port(find_available_port(self.params['port']))
        # 将进程处理改回默认，防止worker启动其他进程时无法监听如lmcache
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        if self.port() <= 0:
            print("Unavailable Port, Abort")
            return
        self.params['port'] = self.port()

        # 检查是否有传入worker路径
        worker_path = self.params.get('worker-path', None)
        if worker_path is not None:
            pythonpath = self.env.get('PYTHONPATH', "")
            self.env['PYTHONPATH'] = f"{worker_path}/:{worker_path}/FastChat/:{pythonpath}"

        replace_start_file = False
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
            elif k == 'DOCKERFILE_PATH':
                continue
            else:
                self.env[k] = f"{v}"
        if (dockerfile_path := self.params.get('model-env', {}).get('DOCKERFILE_PATH', None)) is not None:
            docker_envs = get_docker_file_envs(dockerfile_path)
            infer_params, infer_envs = convert_docker_envs_to_infer_params(docker_envs, dockerfile_path)
            self.params =  infer_params | self.params # 用户手动输入的优先级更高
            self.env = self.env | infer_envs
        if (max_model_len := self.params.get("max-model-len", None)) is not None:
            self.env["MODEL_MAX_LEN"] = f"{max_model_len}" # 模型长度参数环境变量有关
        self.params.pop('model-env', None)

        if worker_path is not None:
            success = self._setup_custom_worker_env(worker_path, fastchat_dir if replace_start_file else None)
            if not success:
                return
            script_path = os.path.abspath("./services/nlp_infer_worker/run.sh")
            cmds = ["bash", script_path]
        else:
            script_path = os.path.abspath("./services/nlp_infer_worker/start.sh")
            cmds = ["bash", script_path]
            if replace_start_file:
                cmds.append(f"{fastchat_dir}/serve/vllm_worker.py")
            worker_args = " ".join(serialize_params_to_args(self.params))
            cmds.append(worker_args)
        self.proce = subprocess.Popen(
            cmds,
            env=self.env,
            text=True,
            start_new_session=True
        )
    
    @release_placement_group
    def stop(self):
        print("worker resource recylcle")
        if self.proce is None:
            print("process does not start")
            return
        try:
            os.killpg(self.proce.pid, signal.SIGTERM)
            time.sleep(5)
            if (pid := get_pid_by_port(self.port())) > 0:
                os.kill(pid, signal.SIGKILL)
                time.sleep(1)
        except ProcessLookupError:
            print(f"Process on port {self.port()} already terminated")
        except Exception as e:
            print(f"Error killing process: {e}")
    
    def get_node_ip_port(self):
        return self.node_ip(), self.port()

    def is_process_alive(self):
        if self.proce is None:
            return False
        return self.proce.poll() is None
    
    def _setup_custom_worker_env(self, worker_path, fastchat_dir):
        if fastchat_dir is not None:
            self.env['WORKER_VLLM_LOGGING_CONFIG'] = os.path.join(fastchat_dir, "serve/vllm_logging_config.json")
            self.env['WORKER_VLLM_LAUNCHER_FILE'] = os.path.join(fastchat_dir, "serve/vllm_worker.py")
            self.env['VLLM_WORKER_LAUNCHER_SH'] = os.path.join(fastchat_dir, "serve/vllm_worker_launcher.sh")
            self.env['INFER_PARAMS_JSON_FILE'] = os.path.join(fastchat_dir, "serve/infer_params.json")
        else:
            self.env['WORKER_VLLM_LOGGING_CONFIG'] = os.path.join(worker_path, "FastChat/fastchat/serve/vllm_logging_config.json")
            self.env['WORKER_VLLM_LAUNCHER_FILE'] = os.path.join(worker_path, "FastChat/fastchat/serve/vllm_worker.py")
            self.env['VLLM_WORKER_LAUNCHER_SH'] = os.path.join(worker_path, "FastChat/fastchat/serve/vllm_worker_launcher.sh")
            self.env['INFER_PARAMS_JSON_FILE'] = os.path.join(worker_path, "FastChat/fastchat/serve/infer_params.json")
        
        self.env['MODEL_DIR'] = self.params['model-path']
        self.env['PORT'] = str(self.params['port'])
        self.env['ENV_SH'] = os.path.join(worker_path, "conf/env.sh")
        
        if self._check_env_sh_port_conflict(self.env['PORT'], self.env['ENV_SH']):
            print(f"env.sh中定义了PORT变量，与代码设置的端口({self.params['port']})冲突，请移除env.sh中的PORT定义", file=sys.stderr)
            return False
        
        self.env['WORKER_PROMETHEUS_DIR'] = os.path.join('/tmp/prometheus_data', f"worker_{self.work_id}")
        if self.env.get('INFER_LMCACHE_CONFIG_PATH', "").strip() != "":
            self.env['INFER_LMCACHE_CONFIG_PATH'] = os.path.join(worker_path, "lmcache_config.yaml")
        self.env['DEV_MODE'] = "0"
        return True

    def _check_env_sh_port_conflict(self, port, env_sh_path):
        try:
            with open(env_sh_path, 'r', encoding='utf-8') as f:
                content = f.read()
            port_pattern = r'^\s*export\s+PORT\s*=\s*["\']?(\d+)["\']?'
            for line in reversed(content.splitlines()):
                stripped_line = line.strip()
                if stripped_line.startswith('#'):
                    continue
                match = re.match(port_pattern, line)
                if match:
                    env_port = int(match.group(1))
                    return env_port != int(port)
            return False
        except Exception as e:
            return False
