import time
import yaml
from db.rds.busi_db_operation import save_busi_instance
from db.rds.models.busi_instance_model import BUSI_TYPE_SERVICE
import copy
from typing import Tuple
from utils.param import check_vllm_worker_params
from utils.globals import global_config_origin
from utils.resources import get_service_basic_resources
from jobs.v1.models.node import ServiceParam
import uuid
from utils.logger import logger

SERVICE_INIT = 0
SERVICE_RUNNING = 1
SERVICE_CANCELED = 2
SERVICE_STOPPED = 3
SERVICE_FAILED = 4

class Service:
    def __init__(self, params_body: dict):
        self.service_id = str(uuid.uuid4())
        self.user_tag = None
        self.service_params = params_body
        self.service_status = SERVICE_INIT
        self.service_result = {}
        self.service_create_time = time.time()
    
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

    def init_and_check_params(self):
        service_config = copy.deepcopy(global_config_origin.default_service_config)
        for k, v in self.service_params.items():
            service_config[k] = v

        user_tag = service_config.get('user-tag', "system")

        # init worker params
        self.start_worker = service_config.get('start-worker', False)
        self.worker_config = service_config.get('vllm-worker', None)
        self.worker_host = service_config.get('worker-host', '')
        self.worker_port = service_config.get('worker-port', -1)
        self.is_custom_worker = service_config.get('use-custom-worker', False)
        self.worker_resources = service_config.get('worker-resources', {}) | get_service_basic_resources("worker")

        # init api params
        self.start_api = service_config.get('start-api', False)
        self.api_config = service_config.get('vllm-api', None)
        self.api_host = service_config.get('api-host', '')
        self.api_port = service_config.get('api-port', -1)
        self.api_resources = service_config.get('api-resources', {}) | get_service_basic_resources("api")
        self.api_env = service_config.get('api-env', {})
        self.config_file = service_config.get('config-file', None)

        # check params
        if not self.start_worker and not self.start_api and user_tag != 'system':
            raise ValueError("you must start one of api and worker")
        if self.start_worker and self.worker_config is None:
            raise ValueError("you must offer vllm-worker config to start worker")
        if not self.start_worker and (len(self.worker_host)==0 and self.worker_port<=0):
            raise ValueError("pls offer worker host and port when you do not want start worker")
        if self.start_api and self.api_config:
            if self.api_config.get('use-proxy', False) and not self.api_config.get('business', None):
                raise ValueError("you must offer business when you use api proxy")

        # prepare worker params
        if self.start_worker:
            self.num_gpus = self.worker_config.get('num-gpus', 1)
            self.cluster = self.worker_config.get('cluster', None)
            self.worker_config.pop('cluster')
            self.worker_resources = self.worker_resources | {self.cluster: 1}
            
            if self.is_custom_worker:
                self.worker_config['model-env']['DOCKERFILE_PATH'] = f"{self.worker_config['worker-path']}/Dockerfile"
            else:
                default_vllm_worker_config = copy.deepcopy(global_config_origin.default_vllm_worker_config)
                for k, v in self.worker_config.items():
                    if k == 'model-env':
                        for envk, envv in v.items():
                            default_vllm_worker_config[k][envk] = envv
                    else:
                        default_vllm_worker_config[k] = v
                self.worker_config = default_vllm_worker_config
            
            if not check_vllm_worker_params(self.is_custom_worker, self.worker_config):
                raise ValueError("served-model-name or model-path or worker-path is required")
        else:
            self.cluster = None
            self.num_gpus = 0
            self.worker_config = {
                'host': self.worker_host,
                'port': self.worker_port,
            }

        # prepare api aprams
        if self.start_api:
            if self.api_resources is None:
                self.api_resources = {'net-accessible': 1}
            elif self.api_resources.get('net-accessible', None) is None:
                self.api_resources['net-accessible'] = 1
            self.api_config['model-env'] = self.api_env
            self.api_config['config-file'] = self.config_file
        else:
            self.api_config = {
                'host': self.api_host,
                'port': self.api_port,
            }

    def update_worker_resource(self, extra_worker_resources: dict):
        if extra_worker_resources:
            self.worker_resources = self.worker_resources | extra_worker_resources

    def worker_api_ctx(self)->Tuple[ServiceParam, ServiceParam]:
        worker_ctx = ServiceParam(
            params=self.worker_config,
            extra_resources=self.worker_resources,
            num_gpus=self.num_gpus,
            if_start=self.start_worker
        )
        api_ctx = ServiceParam(
            params=self.api_config,
            extra_resources=self.api_resources,
            num_gpus=0,
            if_start=self.start_api
        )
        return worker_ctx, api_ctx