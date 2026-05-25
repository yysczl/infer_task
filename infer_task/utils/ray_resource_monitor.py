import ray
import re
from multiprocessing import Process, Queue
from collections import defaultdict
from typing import Dict, Any

class RayMonitor:
    def __init__(self):
        self._monitor_process: Process | None = None
        self.message_queue: Queue | None = None
        self.result_queue: Queue | None = None
        self._started = False
        self._cached_result: Dict[str, Any] = {}

    def start(self):
        if self._started:
            return
        if self._monitor_process and self._monitor_process.is_alive():
            self._started = True
            return

        self.message_queue = Queue()
        self.result_queue = Queue()

        self._monitor_process = Process(
            target=self._ray_monitor_loop,
            args=(self.message_queue, self.result_queue),
            daemon=True
        )
        self._monitor_process.start()
        self._started = True
        print("Ray Cluster Resource monitor process started!")

    def _ray_monitor_loop(self, message_queue: Queue, result_queue: Queue):
        ray.init(address='auto', ignore_reinit_error=True)
        all_gpu_pattern = re.compile(r'^(gpu_device_\d+\.\d+\.\d+\.\d+_\d+).*?$')
        node_ip_pattern = re.compile(r'^node:(\d+\.\d+\.\d+\.\d+)$')
        resource_prefixes = ['vllm', 'quantization', 'polyflow']
        cluster_names = ['ali', 'ks', 'tx', 'bd']

        while True:
            try:
                message_queue.get() # 阻塞等待消息
                available = ray.available_resources()
                nodes = ray.nodes()
                node_resources_dict = defaultdict(lambda: {'num-gpus': 0, 'total-gpus': 0})
                ip_gpu_devices = defaultdict(set)
                
                # 处理节点ip和GPU资源
                for resource_name, available_units in available.items():
                    # 提取节点IP
                    if node_ip_pattern.match(resource_name):
                        node_ip = resource_name.split(':', 1)[1]
                        if node_ip not in node_resources_dict:
                            node_resources_dict[node_ip] = {'num-gpus': 0, 'total-gpus': 0}
                    # 匹配所有gpu_device资源键，将其添加到对应IP的集合中
                    elif all_gpu_pattern.match(resource_name) and available_units > 0:
                        match = all_gpu_pattern.match(resource_name)
                        device_key = match.group(1)
                        ip = device_key.split('_')[2]  # gpu_device_{ip}_{index}
                        ip_gpu_devices[ip].add(device_key)
                        # 统计没有被占用的GPU数量
                        group_name = device_key + "_group"
                        has_group_resource = any(key.startswith(group_name) for key in available.keys())
                        if not has_group_resource:
                            node_resources_dict[ip]['num-gpus'] += 1
                
                # 根据集合元素个数统计每个IP的total-gpus数量
                for ip, gpu_set in ip_gpu_devices.items():
                    node_resources_dict[ip]['total-gpus'] = len(gpu_set)
                
                # 处理其他资源类型和机房信息
                for node in nodes:
                    if node.get('Alive', False):
                        ip_address = node.get('NodeManagerAddress')
                        for resource, amount in node['Resources'].items():
                            # 记录ip对应的机房
                            if resource in cluster_names:
                                node_resources_dict[ip_address]['cluster'] = resource
                            # 处理其他自定义资源
                            elif any(str(resource).startswith(prefix) for prefix in resource_prefixes):
                                node_resources_dict[ip_address][resource] = node_resources_dict[ip_address].get(resource, 0.0) + amount
                            elif resource.startswith("gpu_") and not resource.startswith("gpu_device_"):
                                node_resources_dict[ip_address]['gpu_type'] = {resource: amount}
                            elif resource == 'online':
                                node_resources_dict[ip_address]['online'] = 'online'

                result_queue.put(dict(node_resources_dict))
            except KeyboardInterrupt:
                break
            except Exception as e:
                print("Error in Ray monitor:", e)

    def get_result(self, timeout=10, source='manual') -> Dict[str, Any]:
        if source=='auto':
            return self._cached_result
        else:
            if self.message_queue:
                self.message_queue.put("fetch")
            try:
                result = self.result_queue.get(timeout=timeout)
                self._cached_result = result
                return result
            except:
                return {"error": "Timeout waiting for GPU resource info"}
    
    def stop(self):
        if self._monitor_process.is_alive():
            self._monitor_process.kill()


ray_monitor_instance = RayMonitor()

def start_ray_monitor():
    ray_monitor_instance.start()

def stop_ray_monitor():
    ray_monitor_instance.stop()

def get_ray_resource_info(timeout=10, source='manual'):
    return ray_monitor_instance.get_result(timeout=timeout, source=source)