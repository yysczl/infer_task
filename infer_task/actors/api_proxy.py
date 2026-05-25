import ray
import os
import time
import signal
import subprocess
from actors.base import BaseActor
from utils.connect import find_available_port, get_pid_by_port
from utils.param import serialize_params_to_args
from utils.decorator import try_hold_placement_group, release_placement_group

@ray.remote
class APIProxyActor(BaseActor):
    def __init__(self, proxy_id: str, params: dict, resources):
        super().__init__(resources)
        self.proxy_id = proxy_id
        self.params = params
        self.resources = resources
        self.proce = None
    
    @try_hold_placement_group
    def start(self):
        print("Starting proxy server...")
        self.set_port(find_available_port(self.params['port']))
        if self.port() <= 0:
            print("Unavailable Port, Abort")
            return
        
        script_path = os.path.abspath("./services/proxy_service/start.sh")

        proxy_params = {
            'port': self.port(),
            'worker-host': self.params.get('worker-host', ''),
            'worker-port': self.params.get('worker-port', ''),
            'business': self.params.get('business', '')
        }
        
        args = serialize_params_to_args(proxy_params)
        cmds = ["bash", script_path] + args
        
        self.proce = subprocess.Popen(
            cmds,
            env=self.env,
            text=True,
            start_new_session=True
        )
        print(f"Proxy server started on {self.node_ip()}:{self.port()}")

    @release_placement_group
    def stop(self):
        print("proxy resource recycle")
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
        return self.proce is not None and self.proce.poll() is None
