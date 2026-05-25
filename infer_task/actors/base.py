import ray
import os
import sys
from utils.gpu_status import get_gpu_idles
from ray.util.placement_group import placement_group, PlacementGroup

class BaseActor(object):
    def __init__(self, resources):
        self._node_ip = ""
        self._port = -1
        self.resources = resources
        self.pg = None
        self.env = os.environ.copy()
    
    def node_ip(self):
        if len(self._node_ip) <= 0:
            self._node_ip = ray.util.get_node_ip_address()
        return self._node_ip
    
    def port(self):
        return self._port

    def set_port(self, port):
        self._port = port
    
    def node_id(self):
        ray_ctx=ray.get_runtime_context()
        ray_node_id = ray_ctx.get_node_id()
        for node in ray.nodes():
            if node["NodeID"] == ray_node_id:
                for k in node["Resources"]:
                    if k.startswith("pod_id_"):
                        return k
        return None
    
    def get_actor_infos(self):
        return self.node_ip(), self.port(), self.node_id()
    
    def check_and_hold_placement_group(self)->tuple[PlacementGroup, bool]:
        cuda_devices = os.getenv("RAY_CUDA_VISIBLE_DEVICES", "")
        print(f"resources : {self.resources}, cuda: {cuda_devices}", file=sys.stderr)
        if self.resources.get('num_gpus', 0) <= 0:
            return None, True
        cuda_list = []
        
        if len(user_cuda_devices := self.resources.get("CUDA_VISIBLE_DEVICES", "").strip()) != 0:
            # 用户如果指定了设备id，则使用用户指定的，不满足直接退出
            cuda_list = user_cuda_devices.split(",")
        elif len(cuda_devices) > 0:
            cuda_list = cuda_devices.split(",")
        gpu_idles = get_gpu_idles(cuda_list)
        for gpu_id, idle in gpu_idles.items():
            if idle <= 0.1: #空载小于0.1，不认为卡可用
                cuda_list.remove(gpu_id)
        print(cuda_list, gpu_idles, file=sys.stderr)

        all_gpu_resources = []
        for cuda in cuda_list:
            gpu_name = "gpu_device_" + self.node_ip() + f"_{cuda}"
            all_gpu_resources.append(gpu_name)
            gpu_idles[gpu_name] = gpu_idles[cuda]
        
        available_gpu_resources = {}
        cluster_resources = ray.cluster_resources()
        for gpu in all_gpu_resources:
                available_gpu_resources[gpu] = int(cluster_resources.get(gpu, 0.0))
                placement_resource = gpu+"_"
                for k in cluster_resources.keys():
                    if k.startswith(placement_resource):
                        available_gpu_resources[gpu] = 0
                if available_gpu_resources[gpu] <= 0:
                    available_gpu_resources.pop(gpu)
        if len(available_gpu_resources) < self.resources['num_gpus']:
            return None, False
        sorted_gpu_ids = sorted(available_gpu_resources, key=lambda k: gpu_idles[k], reverse=True)
        print(sorted_gpu_ids, file=sys.stderr)
        bundle = {}
        cuda_gpus = []
        min_num = (1 << 31) - 1
        for gpu in sorted_gpu_ids:
            if len(cuda_gpus) >= self.resources['num_gpus']:
                break
            bundle[gpu] = 1
            cuda_gpus.append(gpu.split("_")[-1])
            min_num = min(min_num, available_gpu_resources[gpu])
            
        print(bundle, file=sys.stderr)
        pg = placement_group(bundles=[bundle] * min_num, strategy="STRICT_SPREAD")
        is_placed = pg.wait(timeout_seconds=10)
        if is_placed:
            self.pg = pg
            self.env['CUDA_VISIBLE_DEVICES'] = ",".join(cuda_gpus)
        print(f"actor use GPU:{self.env['CUDA_VISIBLE_DEVICES']}")
        return pg, is_placed
    
    def release_placemen_group(self):
        if self.pg is not None:
            ray.util.remove_placement_group(self.pg)
        self.pg = None
