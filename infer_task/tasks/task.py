import yaml
import copy
import uuid
from notifier.notify_manager import NotifyManager
from db.rds.busi_db_operation import save_busi_instance
from db.rds.models.busi_instance_model import BUSI_TYPE_CMD

TASK_INIT = 0
TASK_RUNNING = 1
TASK_CANCELED = 2
TASK_STOPPED = 3

class Task:
    def __init__(self, user_tag=None):
        self.task_id = str(uuid.uuid4())
        self.user_tag = user_tag
        self.task_params = {}
        self.task_status = TASK_INIT
        self.task_result = {}
        self.cmd_process = None
        self.notifier : NotifyManager = None

    def __getstate__(self):
        cmd_process = self.__dict__.pop("cmd_process", None)
        notifier = self.__dict__.pop("notifier", None)
        state = copy.deepcopy(self.__dict__)
        self.__dict__["cmd_process"] = cmd_process
        self.__dict__["notifier"] = notifier
        return state

    def update(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)
        state = self.__getstate__()
        yaml_str = yaml.dump(state, allow_unicode=True, default_flow_style=False)
        save_busi_instance(self.user_tag, self.task_id, self.task_status, BUSI_TYPE_CMD, yaml_str)
