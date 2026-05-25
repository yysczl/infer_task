from typing import List, Dict, Any, Union
from dataclasses import dataclass, field
from mpcomm.mp_data import NodeResult
from mpcomm.common import RESULT_SUCC, RESULT_FAILED
from manager.resource_manager import AllocatedResource

NODE_STATUS_INIT=0
NODE_STATUS_RUNNING=1
NODE_STATUS_ERROR=3
NODE_STATUS_SUCCESS=6

@dataclass
class BaseParam:
    params: Union[List[List[Any]], Dict] = None
    extra_resources: Dict = None
    num_gpus: int = 0

@dataclass
class ServiceParam(BaseParam):
    if_start: bool = True

@dataclass
class ParamsCtx:
    worker_ctx: ServiceParam = None
    api_ctx: ServiceParam = None
    cmds_ctx: BaseParam = None
    resource_ctx: List[AllocatedResource] = None

@dataclass
class Node:
    node_id: str = None
    alias_name: str = None
    params_ctx: ParamsCtx = None
    dependencies: List['Node'] = field(default_factory=list)
    status: int = NODE_STATUS_INIT
    result: NodeResult = None
    
    @staticmethod
    def create(node_id: str, params_ctx: ParamsCtx, alias_name: str = None) -> 'Node':
        return Node (
            node_id=node_id,
            alias_name=alias_name if alias_name else node_id,
            params_ctx=params_ctx,
            dependencies=[],
            status=NODE_STATUS_INIT,
            result=None,
        )
    
    def update_node_ip(self, node_ip: str):
        self.params_ctx.cmds_ctx.extra_resources.update({node_ip: 1})

    def add_dependency(self, dependency_node: 'Node'):
        if dependency_node not in self.dependencies:
            self.dependencies.append(dependency_node)
    
    def can_run(self) -> bool:
        if self.status != NODE_STATUS_INIT:
            return False
        if not self.dependencies:
            return True
        for dep_node in self.dependencies:
            if dep_node.status != NODE_STATUS_SUCCESS:
                return False
        return True
    
    def update(self, result: NodeResult=None):
        self.result = result
        if result.status == RESULT_SUCC:
            self.status = NODE_STATUS_SUCCESS
        elif result.status == RESULT_FAILED:
            self.status = NODE_STATUS_ERROR
    
    def is_success(self) -> bool:
        return self.status == NODE_STATUS_SUCCESS
    
    def is_failed(self) -> bool:
        return self.status == NODE_STATUS_ERROR
    
    def is_running(self) -> bool:
        return self.status == NODE_STATUS_RUNNING
    
    def set_running(self):
        self.status = NODE_STATUS_RUNNING
    
    def update_params(self, cmds_ctx):
        self.params_ctx.cmds_ctx = cmds_ctx

