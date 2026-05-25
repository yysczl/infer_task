import ray
import subprocess
import signal
from actors.base import BaseActor
from utils.printer import print_stderr
from utils.decorator import try_hold_placement_group, release_placement_group

@ray.remote
class CustomV2Actor(BaseActor):
    def __init__(self, extra_env: dict[str, any], resources, result_writer):
        super().__init__(resources)
        for k, v in extra_env.items():
            self.env[k] = f"{v}"
        self.result_writer = result_writer

    def hold_resources(self):
        _, is_placed = self.check_and_hold_placement_group()
        if not is_placed:
            print_stderr("Unable get enough resources")
            return False
        return True

    def start(self, cmd)->bool:
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        if not isinstance(cmd, list) or len(cmd) <= 0:
            return False
        cmd = [str(item).lower() if isinstance(item, bool) else str(item) for item in cmd]
        proce = subprocess.Popen(
            cmd,
            env=self.env,
            text=True
        )
        return_code = proce.wait()
        if return_code != 0:
            return False
        return True
    
    def release_resources(self):
        return self.release_placemen_group()
    
    def generate_result(self):
        if self.result_writer is not None and hasattr(self.result_writer, "generate_result") :
            return self.result_writer.generate_result()
        return None, None
