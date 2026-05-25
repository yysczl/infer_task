from typing import List, Optional, Any, Dict, Union, Tuple, Callable
from jobs.v1.models.node import Node, ParamsCtx
from mpcomm.mp_data import NodeResult
from dataclasses import dataclass, field
from mpcomm.common import RESOURCE_TYPE_SAME_IP

PIPELINE_STATUS_INIT=0
PIPELINE_STATUS_RUNNING=1
PIPELINE_STATUS_ERROR=3
PIPELINE_STATUS_SUCCESS=6

@dataclass
class Pipeline:
    pipeline_id: str = None
    nodes: List[Node] = field(default_factory=list)
    named_nodes: Dict[str, Tuple[Node, Callable]] = field(default_factory=dict)
    current_index: int = -1
    status: int = PIPELINE_STATUS_INIT
    _node_autoincr_idx: int = 0
    # 资源字典，存储 file_group、file_target、model_dir 等
    resources: Dict[str, Union[Any, Dict]] = field(default_factory=dict)
    # 资源释放函数名字典，key与resources的key一致，value为释放该资源的函数名（字符串）
    resource_release_func_names: Dict[str, Optional[str]] = field(default_factory=dict)
    # 调度时需要更新的资源
    cmd_resource_type: int = RESOURCE_TYPE_SAME_IP
    cmd_last_node_ip: str = None
    
    @staticmethod
    def create(pipeline_id: str) -> 'Pipeline':
        return Pipeline(pipeline_id=pipeline_id)
    
    def add_node(self, params_ctx: ParamsCtx, alias_name: str = None, node_fn: Callable = None) -> 'Node':
        node_id = self.pipeline_id + '_' + str(self._node_autoincr_idx)
        node = Node.create(node_id, params_ctx, alias_name)
        self.nodes.append(node)
        self.named_nodes[node.alias_name] = (node, node_fn)
        self._node_autoincr_idx += 1
    
    def update_node_params(self, node_name: str):
        fn = self.get_node_fn_by_name(node_name)
        if fn:
            node = self.get_node_by_name(node_name)
            cmds_ctx = fn()
            node.update_params(cmds_ctx)
            # 运行node前，更新node资源 cmd_last_node_ip
            # TODO 如果后续不同Node间调用要求不同，则可以做到Node中，检查前一个情况
            if self.cmd_resource_type == RESOURCE_TYPE_SAME_IP and self.cmd_last_node_ip:
                node.update_node_ip(self.cmd_last_node_ip)

    def get_node_fn_by_name(self, name: str):
        if not self.named_nodes.get(name, None):
            return None
        return self.named_nodes.get(name)[1]

    def get_node_by_name(self, name: str):
        if not self.named_nodes.get(name, None):
            return None
        return self.named_nodes.get(name)[0]
    
    def get_runnable_node(self) -> Optional[Node]:
        if self.status in [PIPELINE_STATUS_SUCCESS, PIPELINE_STATUS_ERROR]:
            return None

        # 前一个节点完成后才能运行下一个节点
        if self.current_index >= 0:
            prev_node = self.nodes[self.current_index]
            if not prev_node.is_success():
                return None
        
        next_index = self.current_index + 1
        if next_index < len(self.nodes):
            node = self.nodes[next_index]
            if node.can_run():
                return node
        return None
    
    async def update(self, node_id: str, result: NodeResult = None):
        node_index = int(node_id.rsplit('_')[2])
        node = self.nodes[node_index]
        node.update(result)
        # node完成后，更新pipeline资源 cmd_last_node_ip
        if result and result.cmds_result:
            self.cmd_last_node_ip = result.cmds_result.cmds_info.node_ip
        self.current_index = node_index
        self.update_status()

    def update_status(self):
        if self.has_failed_node():
            self.status = PIPELINE_STATUS_ERROR
        elif self.all_node_success():
            self.status = PIPELINE_STATUS_SUCCESS

    def all_node_success(self) -> bool:
        return all(node.is_success() for node in self.nodes)
    
    def has_failed_node(self) -> bool:
        return any(node.is_failed() for node in self.nodes)

    def is_success(self) -> bool:
        return self.status == PIPELINE_STATUS_SUCCESS
    
    def is_failed(self) -> bool:
        return self.status == PIPELINE_STATUS_ERROR
    
    def set_error(self):
        self.status = PIPELINE_STATUS_ERROR
    
    def set_success(self):
        self.status = PIPELINE_STATUS_SUCCESS
    
    def set_running(self, node_id: str):
        self.status = PIPELINE_STATUS_RUNNING
        node_index = int(node_id.rsplit('_')[2])
        node = self.nodes[node_index]
        node.set_running()
    
    def set_resources(self, key: str, value: Any, release_func_name: Optional[str] = None):
        self.resources[key] = value
        if release_func_name:
            self.resource_release_func_names[key] = release_func_name
    
    def get_resources(self, key: str, sub_key: str = None) -> Any:
        resource = self.resources.get(key, None)
        if sub_key and isinstance(resource, dict):
            return resource.get(sub_key, None)
        return resource


