import uuid
import copy
from notifier.notify_manager import NotifyManager
import re
import importlib
import yaml
import time
from mpcomm.common import RESOURCE_TYPE_RANDOM

JOB_STATUS_INIT=0
JOB_STATUS_RUNNING=1
JOB_STATUS_CANCELED=2
JOB_STATUS_FINISHED=3
JOB_STATUS_FAILED=4



class BaseJob(object):
    def __init__(self):
        self.job_id = str(uuid.uuid4())
        self.job_internal_status_kwargs = {}
        self.status = JOB_STATUS_INIT
        self.cmd_process = None
        self.service_process = None
        self.notifier : NotifyManager = None
        self.results = {}
        self.create_time = time.time()
        self.cmd_resource_type = RESOURCE_TYPE_RANDOM    
        self.cmd_last_node_ip = None
    def __getstate__(self):
        cmd_process = self.__dict__.pop("cmd_process", None)
        servic_process = self.__dict__.pop("service_process", None)
        notifier = self.__dict__.pop("notifier", None)
        state = copy.deepcopy(self.__dict__)
        self.__dict__["cmd_process"] = cmd_process
        self.__dict__["service_process"] = servic_process
        self.__dict__["notifier"] = notifier
        return state

    def __setstate__(self, state):
        for key, value in state.items():
            setattr(self, key, value)
    
    def update(self):
        from db.rds.busi_db_operation import save_busi_instance
        from db.rds.models.busi_instance_model import BUSI_TYPE_JOB
        state = self.__getstate__()
        state['_class_name'] = self.__class__.__name__
        yaml_str = yaml.dump(state, allow_unicode=True, default_flow_style=False)
        save_busi_instance(
            user_tag = self.user_tag,
            busi_id = self.job_id,
            busi_status = self.status,
            busi_type = BUSI_TYPE_JOB,
            busi_instance = yaml_str
        )
    def delete_from_db(self) -> bool:
        from db.rds.busi_db_operation import delete_busi_instance
        from db.rds.models.busi_instance_model import BUSI_TYPE_JOB
        return delete_busi_instance(
            busi_id = self.job_id,
            busi_type = BUSI_TYPE_JOB
        )
    @classmethod
    def replay(cls, instance_str: str):
        ins_dict = yaml.load(instance_str, Loader=yaml.UnsafeLoader)
        # 根据类名确定实际的类
        class_name = ins_dict.pop('_class_name', None)
        if class_name is None:
            raise ValueError("Missing '_class_name' in instance data")
        else:
            try:
                # PreProductJob -> pre_product_job
                module_name = re.sub(r'(?<!^)(?=[A-Z])', '_', class_name).lower()
                full_module_name = f'jobs.{module_name}'
                module = importlib.import_module(full_module_name)
                target_class = getattr(module, class_name)
                instance = target_class.__new__(target_class)
            except (ImportError, AttributeError):
                raise ValueError(f"Cannot find or import class '{class_name}' for replay")
            
        for k, v in ins_dict.items():
            setattr(instance, k, v)
        return instance

    def need_services(self) -> bool:
        return True

    #这个可以考虑重构，一部分数据可能需要写入数据库
    def record_internal_status(self, stored, **kwargs):
        if (cmd_process := kwargs.pop("cmd_process", None)) is not None:
            self.cmd_process = cmd_process
        if (service_process := kwargs.pop("service_process", None)) is not None:
            self.service_process = service_process
        if (results := kwargs.pop("results", None)) is not None:
            self.results = results
        if (status := kwargs.pop("status", None)) is not None:
            self.status = status
        self.job_internal_status_kwargs = self.job_internal_status_kwargs | kwargs
        if stored:
            self.update()
    
    def generate_notifier(self, notify_type, robot_name):
        self.notifier = NotifyManager(notify_type, robot_name)
    
    def send_notify(self, msg_params):
        if self.notifier is None:
            return
        self.notifier.send(msg_params)
    
    async def release_job_custom_resource(self):
        pass