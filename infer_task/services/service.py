import time
import yaml
from db.rds.busi_db_operation import save_busi_instance
from db.rds.models.busi_instance_model import BUSI_TYPE_SERVICE

SERVICE_INIT = 0
SERVICE_RUNNING = 1
SERVICE_CANCELED = 2
SERVICE_STOPPED = 3
SERVICE_FAILED = 4

class Service:
    def __init__(self):
        self.service_id = None
        self.user_tag = None
        self.service_params = {}
        self.service_status = SERVICE_INIT
        self.service_result = {}
        self.service_create_time = time.time() #服务实例创建时间作为默认服务启动时间
    
    def update(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)
        if self.service_id and self.user_tag and self.user_tag != 'system':
            service_yaml = yaml.dump(self.__dict__, allow_unicode=True, default_flow_style=False)
            save_busi_instance(self.user_tag, self.service_id, 
                                    self.service_status, BUSI_TYPE_SERVICE, service_yaml)
    
    @classmethod
    def replay(cls, instance_str: str):
        ins_dict = yaml.load(instance_str, Loader=yaml.UnsafeLoader)
        cls_ins = Service()
        for k, v in ins_dict.items():
            setattr(cls_ins, k, v)
        return cls_ins