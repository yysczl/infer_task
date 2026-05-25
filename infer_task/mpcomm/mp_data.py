from mpcomm.common import INIT, RESULT_SUCC, RESULT_PHASE_CHECK
from dataclasses import dataclass, field

class ProcessData(object):
    id: str
    status: int = INIT
    # result: any
    running_actor_ids: list[str]
    api_service_actor_ids: list[str]
    worker_service_actor_ids: list[str]
    cmd_actor_ids: list[str]
    extra_infos: dict[str, any]

    def __init__(self, id, status=INIT):
        self.id = id
        self.status = status
        self.extra_infos = {}
        self.running_actor_ids = []
        self.api_service_actor_ids = []
        self.worker_service_actor_ids = []
        self.cmd_actor_ids = []

    def update_status(self, status):
        self.status = status
    
    def update_actor_ids(self, add_running_actor_id=None, remove_running_actor_id=None, 
                         api_actor_id=None, worker_actor_id=None, cmd_actor_id=None):
        if remove_running_actor_id is not None:
            self.running_actor_ids.remove(remove_running_actor_id)
        if add_running_actor_id is not None:
            self.running_actor_ids.append(add_running_actor_id)
        if api_actor_id is not None:
            self.api_service_actor_ids.append(api_actor_id)
        if worker_actor_id is not None:
            self.worker_service_actor_ids.append(worker_actor_id)
        if cmd_actor_id is not None:
            self.cmd_actor_ids.append(cmd_actor_id)

    def update_extra_infos(self, infos):
        self.extra_infos = self.extra_infos | infos

@dataclass
class BaseInfo:
    actor_id: str = None
    status: int = RESULT_SUCC
    failed_log: str = None

@dataclass
class ServiceInfo(BaseInfo):
    ip: str = ""
    port: int = -1
    pod_id: str = None

@dataclass
class ServiceResult:
    api_info: ServiceInfo = None
    worker_info: ServiceInfo = None


@dataclass
class CmdsInfo(BaseInfo):
    node_ip: str = ""
    pod_id: str = None
    result: any = None
    placeholder_info: dict = field(default_factory=dict)

@dataclass
class CmdsResult:
    cmds_info: CmdsInfo = None

@dataclass
class ErrorInfo:
    msg: str = ""

@dataclass
class NodeResult:
    node_id: str = ""
    status: int = RESULT_SUCC
    phase: int = RESULT_PHASE_CHECK
    service_result: ServiceResult = None
    cmds_result: CmdsResult = None
    error_info: ErrorInfo = None