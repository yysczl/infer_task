import uuid
import copy
from notifier.notify_manager import NotifyManager
import re
import importlib
import yaml
import time
from jobs.v1.models.pipeline import Pipeline
from jobs.v1.models.node import Node, ParamsCtx
from typing import List, Tuple, Dict, Any, Callable
from abc import ABC, abstractmethod
from mpcomm.mp_data import NodeResult
from jobs.local_job_operator import save_local_job_info
from jobs.v1.models.placeholder import Placeholder
from manager.resource_manager import AllocatedResource


JOB_STATUS_INIT=0
JOB_STATUS_RUNNING=1
JOB_STATUS_CANCELED=2
JOB_STATUS_FINISHED=3
JOB_STATUS_FAILED=4
JOB_STATUS_PENDING=5

class BaseJob(ABC):
    def __init__(self):
        self.job_id = str(uuid.uuid4())+"#v1"
        self.status = JOB_STATUS_INIT
        self.results = {}
        self.pipelines: List[Pipeline] = []
        self.notifier : NotifyManager = None
        self.create_time = time.time()
        self.elapsed_seconds = 0
        self.all_node_nums = 0
        self.completed_node_nums = 0
        self.node_dependences: List[Tuple[str, str]] = []
        self._pipeline_autoincr_idx = 0
        self.allocated_resource: Dict[str, AllocatedResource] = {}
        self.placeholders = []
        self.resource_params = {}

    def __getstate__(self):
        notifier = self.__dict__.pop("notifier", None)
        state = copy.deepcopy(self.__dict__)
        self.__dict__["notifier"] = notifier
        return state
    
    def __setstate__(self, state):
        for key, value in state.items():
            setattr(self, key, value)
    
    def save_to_db(self):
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
                full_module_name = f'jobs.v1.{module_name}'
                module = importlib.import_module(full_module_name)
                target_class = getattr(module, class_name)
            except (ImportError, AttributeError):
                raise ValueError(f"Cannot find or import class '{class_name}' for replay")
            
        if 'params_body' in ins_dict:
            instance = target_class(ins_dict['params_body'])
            instance.job_id = ins_dict['job_id']
        else:
            raise ValueError("Missing 'params_body' in instance data")
        return instance

    def generate_notifier(self, notify_type, robot_name):
        self.notifier = NotifyManager(notify_type, robot_name)
    
    def send_notify(self, msg_params):
        if self.notifier is None:
            return
        self.notifier.send(msg_params)
    
    @abstractmethod
    def notify_result(self):
        pass
    
    @abstractmethod
    async def build_pipelines(self):
        pass
    
    @abstractmethod
    def pre_process(self):
        pass
    
    @abstractmethod
    def update_params_based_allocated_resources(self):
        pass
    
    def update_placeholder(self, node_result: NodeResult):
        pass

    def create_pipeline(self):
        pipeline_id = self.job_id + '_' + str(self._pipeline_autoincr_idx)
        pipeline = Pipeline.create(pipeline_id)
        self.pipelines.append(pipeline)
        self._pipeline_autoincr_idx += 1
        return pipeline
    
    def add_node_to_pipeline(self, pipeline: Pipeline, node_params: ParamsCtx, node_name: str = None, node_fn: Callable = None):
        pipeline.add_node(node_params, node_name, node_fn)
        self.all_node_nums += 1

    def update_node_params(self, node: Node):
        pipeline_index = int(node.node_id.rsplit('_')[1])
        pipeline = self.pipelines[pipeline_index]
        pipeline.update_node_params(node.alias_name)

    def get_runnable_nodes(self) -> List[Node]:
        runnable_nodes = []
        for pipeline in self.pipelines:
            if pipeline.is_success():
                continue
            node = pipeline.get_runnable_node()
            if node is not None:
                runnable_nodes.append(node)
        
        return runnable_nodes
    
    def all_pipeline_success(self) -> bool:
        return all(pipeline.is_success() for pipeline in self.pipelines)
    
    def has_failed_pipeline(self) -> bool:
        return any(pipeline.is_failed() for pipeline in self.pipelines)
    
    def pipelines_len(self) -> int:
        return len(self.pipelines)

    def set_pipeline_running(self, node_id: str):
        pipeline_index = int(node_id.rsplit('_')[1])
        pipeline = self.pipelines[pipeline_index]
        pipeline.set_running(node_id)
    
    async def update(self, node_id: str, result: 'NodeResult' = None):
        pipeline_index = int(node_id.rsplit('_')[1])
        pipeline = self.pipelines[pipeline_index]
        await pipeline.update(node_id, result)
        self._update_job_status()
        self.completed_node_nums += 1
    
    def process_results(self):
        results = {}
        cmds_result = None
        worker_result = None
        api_result = None
        for pipeline in self.pipelines:
            for node in pipeline.nodes:
                if node.result:
                    # TODO process service result
                    if node.result.cmds_result:
                        cmds_result = node.result.cmds_result.cmds_info.result
                    if node.result.service_result:
                        worker_result = node.result.service_result.worker_info
                    if node.result.service_result :
                        api_result = node.result.service_result.api_info
                results[node.node_id] = cmds_result
                # 失败立即返回，所以job.results的err_msg里只有一个失败信息
                if node.is_failed():
                    self.results = {"results": results, "err_msg": node.result.error_info.msg}
                    return results
        self.results = {"results": results}
        return results
    
    def build_job(self) -> bool:
        try:
            self.set_running()
            self.build_pipelines()
            self.build_pipelines_dependencies()
            return True
        except Exception as e:
            self.set_failed()
            self.results = {"results": {}, "err_msg": str(e)}
            return False
        finally:
            save_local_job_info(self)
            self.save_to_db()

    def failed_and_save(self, err_msg: str):
        self.set_failed()
        self.results = {"results": {}, "err_msg": err_msg}
        save_local_job_info(self)
        self.save_to_db()
    
    def pending_and_save(self):
        self.set_pending()
        save_local_job_info(self)
        self.save_to_db()

    def post_process_job(self):
        self.elapsed_seconds = time.time() - self.create_time
        results = self.process_results()
        if not self.is_canceled():
            self.notify_result()
        self.save_to_db()
        return results

    def add_node_dependency(self, node_name: str, depended_node_name: str):
        self.node_dependences.append((depended_node_name, node_name))

    def build_pipelines_dependencies(self):
        for noded_name, node_name in self.node_dependences:
            depend_node, node = None, None
            for pipeline in self.pipelines:
                if actual_depend_node := pipeline.get_node_by_name(noded_name):
                    depend_node = actual_depend_node
                if actual_node := pipeline.get_node_by_name(node_name):
                    node = actual_node

            if depend_node and node:
                node.add_dependency(depend_node)

    def _update_job_status(self):
        if self.has_failed_pipeline():
            self.status = JOB_STATUS_FAILED
        elif self.all_pipeline_success():
            self.status = JOB_STATUS_FINISHED

    def is_completed(self) -> bool:
        return self.status == JOB_STATUS_FINISHED

    def is_running(self) -> bool:
        return self.status == JOB_STATUS_RUNNING
    
    def is_failed(self) -> bool:
        return self.status == JOB_STATUS_FAILED
    
    def is_canceled(self) -> bool:
        return self.status == JOB_STATUS_CANCELED
    
    def set_canceled(self):
        self.status = JOB_STATUS_CANCELED

    def set_running(self):
        self.status = JOB_STATUS_RUNNING
    
    def set_completed(self):
        self.status = JOB_STATUS_FINISHED

    def set_failed(self):
        self.status = JOB_STATUS_FAILED
    
    def set_pending(self):
        self.status = JOB_STATUS_PENDING
    
    def is_pending(self) -> bool:
        return self.status == JOB_STATUS_PENDING
    
    def get_job_resource_params(self) -> Dict[str, Any]:
        return self.resource_params
    
    def get_job_allocated_resource(self) -> Dict[str, Any]:
        return self.allocated_resource
    
    def update_allocated_resource_and_params(self, allocated_resource: Dict[str, Any]):
        self.allocated_resource = allocated_resource
        self.update_params_based_allocated_resources()
    
    def clear_allocated_resouce(self):
        self.allocated_resource = {}
    
    def get_gpu_infos_from_allocated_resource(self):
        gpu_allocated_infos = self.allocated_resource.get('gpu', None)
        if not gpu_allocated_infos:
            return None
        assert len(gpu_allocated_infos.acquire_group) == 4
        if gpu_allocated_infos.acquire_group[0] == 'online':
            pod_type, gpu_type, cluster, ip = \
                gpu_allocated_infos.acquire_group[0], gpu_allocated_infos.acquire_group[1], \
                gpu_allocated_infos.acquire_group[2], gpu_allocated_infos.acquire_group[3]
        else:
            pod_type, cluster, gpu_type, ip = \
                gpu_allocated_infos.acquire_group[0], gpu_allocated_infos.acquire_group[1], \
                gpu_allocated_infos.acquire_group[2], gpu_allocated_infos.acquire_group[3]
        return (pod_type, gpu_type, cluster, ip)
    
    def get_result_writer(self, node: "Node"):
        return self.result_writer
    
    def add_placeholders(self, placeholder_name: str)-> Placeholder:
        ph = Placeholder(placeholder_name)
        self.placeholders.append(ph)
        return ph
    
    def update_placeholder(self, node_result: 'NodeResult'):
        placeholder_dict = (
            node_result
            and node_result.cmds_result
            and node_result.cmds_result.cmds_info
            and node_result.cmds_result.cmds_info.placeholder_info
        )
        if not placeholder_dict:
            return
        for ph in self.placeholders:
            if ph.name() in placeholder_dict:
                ph.place(placeholder_dict[ph.name()])
