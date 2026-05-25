import ray
import time
from actors.api import InferAPIActor
from actors.worker import InferWorkerActor
from actors.customv2 import CustomV2Actor
from scheduler.common import _check_actor_alive, _get_actor_id
from mpcomm.common import RESULT_FAILED, RESULT_SUCC, RESULT_PHASE_SERVICE, RESULT_PHASE_CMDS
from mpcomm.common import NodeInvalidError
from utils.connect import check_request, REQUEST_SUCC, REQUEST_EXPCETION
from utils.ray_log import get_actor_log
from mpcomm.mp_data import ServiceResult, ServiceInfo, CmdsResult, CmdsInfo, NodeResult, ErrorInfo
from utils.http_convert import add_http_prefix

def replace_cmd_placeholder(substitutions: dict, cmds: list):
    ## 约定，如果使用service所在的ip和port，那么可以使用占位符在cmd中占位，在执行时，调用该方法占位，目前占位符有worker_ip,worker_port,api_ip,api_port
    for k, v in substitutions.items():
        for cmd in cmds:
            for idx, c in enumerate(cmd):
                if isinstance(c, str):
                    c = c.replace("{" + k + "}", f"{v}")
                cmd[idx] = c
    return cmds

def verify_node(node: "Node"):
    if not node.is_running():
        return NodeInvalidError
    if node.params_ctx.worker_ctx and node.params_ctx.worker_ctx.params is None:
        return  NodeInvalidError
    if node.params_ctx.api_ctx and node.params_ctx.api_ctx.params is None:
        return  NodeInvalidError
    if node.params_ctx.cmds_ctx and node.params_ctx.cmds_ctx.params is None:
        return  NodeInvalidError

def schedule_node(node: "Node", generator: "Generator"):
    # TODO 是否可以node_scheduler可以涵盖cmd—scheduler，是否可以涵盖service—scheduler
    print(f"[schedule_node] Scheduling Node node_id:{node.node_id}!")
    node_result = NodeResult(node.node_id)
    api_actor, worker_actor = None, None
    try:
        # node校验
        if (err := verify_node(node)) is not None:
            node_result.status = RESULT_FAILED
            node_result.error_info = ErrorInfo(str(err))
            return node_result
        
        # 初始化ray
        ray.init()

        # 执行service
        node_result.phase = RESULT_PHASE_SERVICE
        service_result, api_actor, worker_actor = launch_service(node)
        node_result.service_result = service_result
        if (err_log := check_result([service_result.worker_info, service_result.api_info])) is not None:
            node_result.status = RESULT_FAILED
            node_result.error_info = ErrorInfo(err_log)
            return node_result

        # replace cmd field with service info
        if node.params_ctx.cmds_ctx and node.params_ctx.cmds_ctx.params:
            substitutions = {}
            if service_result.worker_info:
                substitutions["worker_ip"] = service_result.worker_info.ip
                substitutions["worker_port"] = str(service_result.worker_info.port)
            if service_result.api_info:
                substitutions["api_ip"] = service_result.api_info.ip
                substitutions["api_port"] = str(service_result.api_info.port)
            if substitutions:
                replace_cmd_placeholder(substitutions, node.params_ctx.cmds_ctx.params)

        # 执行cmd
        node_result.phase = RESULT_PHASE_CMDS
        cmds_result = run_cmds(node, generator)
        node_result.cmds_result = cmds_result
        if (err_log := check_result([cmds_result.cmds_info])) is not None:
            node_result.status = RESULT_FAILED
            node_result.error_info = ErrorInfo(err_log)
            return node_result

    except Exception as e:
        node_result.status = RESULT_FAILED
        node_result.error_info = ErrorInfo(str(e))
        print(f"[schedule_node] Exception node_id:{node.node_id}! e={e}")
    finally:
        ## 回收
        stop_service(api_actor, worker_actor)
        ray.shutdown()
    print(f"[schedule_node] Node Finished node_id:{node.node_id} !")
    return node_result

def launch_service(node) -> list[ServiceResult, "ApiActor", "WorkerActor"]:
    worker_actor = None
    api_actor = None
    service_result = ServiceResult()
    if node.params_ctx.api_ctx is None and node.params_ctx.worker_ctx is None:
        return ServiceResult(), api_actor, worker_actor
    
    print("Start Infer Api & Worker!")
    worker_ip, worker_port = "", -1
    worker_pod_id = ""
    if node.params_ctx.worker_ctx:
        worker_service_info = ServiceInfo()
        worker_actor_id = ""
        service_result.worker_info = worker_service_info
        worker_params = node.params_ctx.worker_ctx.params
        if node.params_ctx.worker_ctx.if_start:
            worker_resources = node.params_ctx.worker_ctx.extra_resources
            resources_with_gpus = (worker_resources | {}).copy()
            resources_with_gpus['num_gpus'] = node.params_ctx.worker_ctx.num_gpus
            worker_actor = InferWorkerActor.options(num_gpus=node.params_ctx.worker_ctx.num_gpus, resources=worker_resources).remote(node.node_id, worker_params, resources_with_gpus)
            worker_actor_id = _get_actor_id(worker_actor)
            start_time = time.time()
            while not _check_actor_alive(actor=worker_actor):
                if time.time()-start_time > 30:
                    ray.kill(worker_actor)
                    worker_actor = None
                    worker_service_info.status = RESULT_FAILED
                    worker_service_info.failed_log = "worker没有足够资源部署"
                    return service_result, api_actor, worker_actor
                time.sleep(2)
            
            worker_ip, worker_port, worker_pod_id = ray_start_infer_actor(worker_actor)
            if not wait_actor_start_with_timeout(worker_actor, worker_ip, worker_port, 600):
                worker_service_info.failed_log = get_actor_log({"actor_id": worker_actor_id, "length": 50, "log_type": "err"}) ## WARN 获得日志放在这里是有原因的，如果是主进程获得，其他进程再启动无法连接到ray，怀疑该方法内部会连接ray然后启动进程获得上下文出错
                worker_service_info.status = RESULT_FAILED
                return service_result, api_actor, worker_actor
        else:
            worker_ip, worker_port = worker_params['host'], worker_params['port']
        
        worker_service_info.actor_id = worker_actor_id
        worker_service_info.ip, worker_service_info.port = worker_ip, worker_port
        worker_service_info.pod_id = worker_pod_id
        
    if node.params_ctx.api_ctx:
        api_service_info = ServiceInfo()
        api_ip, api_port = "", -1
        api_actor_id = ""
        api_pod_id = ""
        service_result.api_info = api_service_info
        api_params = node.params_ctx.api_ctx.params
        api_params['worker-host'] = worker_ip
        api_params['worker-port'] = worker_port
        if node.params_ctx.api_ctx.if_start:
            if api_params['use-proxy']:
                api_actor = InferAPIActor.options(resources=node.params_ctx.api_ctx.extra_resources).remote(node.node_id, api_params, node.params_ctx.api_ctx.extra_resources)
            else:
                api_actor = InferAPIActor.options(resources=node.params_ctx.api_ctx.extra_resources).remote(node.node_id, api_params, node.params_ctx.api_ctx.extra_resources)
            
            api_actor = InferAPIActor.options(resources=node.params_ctx.api_ctx.extra_resources).remote(node.node_id, api_params, node.params_ctx.api_ctx.extra_resources)
            start_time = time.time()
            while not _check_actor_alive(actor=api_actor):
                if time.time()-start_time > 30:
                    ray.kill(api_actor)
                    api_actor = None
                    api_service_info.status = RESULT_FAILED
                    api_service_info.failed_log = "api没有足够资源部署"
                    return service_result, api_actor, worker_actor
                time.sleep(2)
            api_ip, api_port, api_pod_id = ray_start_infer_actor(api_actor)
            api_actor_id = _get_actor_id(api_actor)
            
            if not wait_actor_start_with_timeout(api_actor, api_ip, api_port, 60):
                api_service_info.status = RESULT_FAILED
                api_service_info.failed_log = get_actor_log({"actor_id": api_actor_id, "length": 50, "log_type": "err"})
                return service_result, api_actor, worker_actor
        else:
            api_ip, api_port = api_params['host'], api_params['port']
        
        api_service_info.actor_id = api_actor_id
        api_service_info.ip, api_service_info.port = api_ip, api_port
        api_service_info.pod_id = api_pod_id

    return service_result, api_actor, worker_actor

def check_result(results):
    for result in results:
        if result and result.status == RESULT_FAILED:
            return result.failed_log

def run_cmds(node: "Node", generator: "Generator") -> CmdsResult:
    cmds_result = CmdsResult()
    cmds_info = CmdsInfo()
    cmds_result.cmds_info = cmds_info

    cmds_resources = node.params_ctx.cmds_ctx.extra_resources
    cmds_params = node.params_ctx.cmds_ctx.params
    resources_with_gpus = (cmds_resources | {}).copy()
    resources_with_gpus['num_gpus'] = node.params_ctx.cmds_ctx.num_gpus
    actor = CustomV2Actor.options(num_gpus=node.params_ctx.cmds_ctx.num_gpus, resources=cmds_resources).remote({}, resources_with_gpus, generator)
    start_time = time.time()
    while not _check_actor_alive(actor=actor):
        if time.time()-start_time > 30:
            ray.kill(actor)
            cmds_info.status = RESULT_FAILED
            cmds_info.failed_log = "cmd没有足够资源部署"
            return cmds_result
        time.sleep(2)
    actor_id = _get_actor_id(actor)
    cmds_info.node_ip, _, cmds_info.pod_id = ray.get(actor.get_actor_infos.remote())
    cmds_info.actor_id = actor_id

    # 占用资源
    if not (is_held := ray.get(actor.hold_resources.remote())):
        cmds_info.failed_log = get_actor_log({"actor_id": actor_id, "length": 50, "log_type": "err"})
        cmds_info.status = RESULT_FAILED
        return cmds_result
    
    # 执行任务
    cmd_step_error = False
    for cmd in cmds_params:
        cmd_result = ray.get(actor.start.remote(cmd))
        if not cmd_result:
            cmds_info.failed_log = get_actor_log({"actor_id": actor_id, "length": 50, "log_type": "err"})
            cmds_info.status = RESULT_FAILED
            cmd_step_error = True
            break
        time.sleep(1)
    
    if not cmd_step_error:
        cmds_info.result, cmds_info.placeholder_info = ray.get(actor.generate_result.remote())
    
    ray.get(actor.release_resources.remote())
    return cmds_result

def stop_service(api_actor, worker_actor):
    if worker_actor:
        ray.get(worker_actor.stop.remote())
    if api_actor:
        ray.get(api_actor.stop.remote())


def ray_start_infer_actor(actor):
    obj_ref = actor.start.remote()
    ray.get(obj_ref)
    time.sleep(10) # 等待10s，等待脚本启动
    ip, port, pod_id = ray.get(actor.get_actor_infos.remote())
    return ip, port, pod_id

def wait_actor_start_with_timeout(actor, ip, port, timeout):
    start_time = time.time()
    status = REQUEST_EXPCETION
    while True:
        if not ray.get(actor.is_process_alive.remote()):
            break
        current_time = time.time()
        elapsed_time = current_time - start_time
        status = check_request(add_http_prefix(f"{ip}:{port}/ready"), 2) 
        if status == REQUEST_SUCC:
            break
        if elapsed_time > timeout:
            print(f"Actor {ip}:{port} start Timeout, pls check log!")
            break
        time.sleep(10)

    return status == REQUEST_SUCC