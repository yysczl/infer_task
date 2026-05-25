import ray
import time
from actors.api import InferAPIActor
from actors.worker import InferWorkerActor
from actors.api_proxy import APIProxyActor
from scheduler.common import _check_actor_alive, _get_actor_id
from mpcomm.operator import update_mpdata_info, mpdata_status
from mpcomm.common import RUNNING, STOPPED, ERROR, FORCE_STOPPING, UNENOUGH_RESOURCES, DATA_TYPE_SERVICE
from utils.connect import check_request, REQUEST_SUCC, REQUEST_EXPCETION
from utils.ray_log import get_actor_log
from services.service import Service
from services.service import SERVICE_STOPPED
from utils.http_convert import add_http_prefix

def start_infer_api_and_worker(service_instance: Service):
    print("Start Infer Api & Worker!")
    params = service_instance.service_params
    service_id = service_instance.service_id
    worker = None
    api = None
    try:
        actor_infos = {}
        if params['start-worker']:
            num_gpus = params['vllm-worker'].get('num-gpus', 1)
            if (cluster := params['vllm-worker'].get('cluster', None)) is not None:
                params['worker-resources'] = params.get('worker-resources', {}) | {cluster: 1}
                params['vllm-worker'].pop('cluster')
            resources_with_gpus = params.get('worker-resources', {}).copy()
            resources_with_gpus['num_gpus'] = num_gpus
            resources_with_gpus['CUDA_VISIBLE_DEVICES'] = params['vllm-worker'].get('model-env', {}).get('CUDA_VISIBLE_DEVICES', "")
            worker = InferWorkerActor.options(num_gpus=num_gpus, resources=params['worker-resources']).remote(service_id, params['vllm-worker'], resources_with_gpus)
            start_time = time.time()
            worker_actor_id = _get_actor_id(worker)
            while not _check_actor_alive(actor=worker):
                if time.time()-start_time > 30:
                    update_mpdata_info(service_id, DATA_TYPE_SERVICE, status=UNENOUGH_RESOURCES, extra_infos={"error_message": "worker没有足够资源部署", "error_actor_id_type": "worker"})
                    ray.kill(worker)
                    worker = None
                    return
                time.sleep(2)
            
            actor_infos[worker_actor_id] = params['vllm-worker']
            update_mpdata_info(service_id, DATA_TYPE_SERVICE, worker_actor_id=worker_actor_id, add_running_actor_id=worker_actor_id)
            worker_ip, worker_port = ray_start_infer_actor(worker)
            if not wait_actor_start_with_timeout(worker, worker_ip, worker_port, 600):
                error_log = get_actor_log({"actor_id": worker_actor_id, "length": 100, "log_type": "err"}) ## WARN 获得日志放在这里是有原因的，如果是主进程获得，其他进程再启动无法连接到ray，怀疑该方法内部会连接ray然后启动进程获得上下文出错
                update_mpdata_info(service_id, DATA_TYPE_SERVICE, status=ERROR, extra_infos={"error_message": "worker启动时间过长可能存在问题，详见worker启动日志", "error_actor_id": worker_actor_id, "error_actor_id_type": "worker", "error_log": error_log})
                return
        else:
            worker_ip, worker_port = params['vllm-worker']['host'], params['vllm-worker']['port']
        api_ip = ""
        api_port = -1
        if params['start-api']:
            ## 对于api需要网络可访问的
            # TODO 使用资源配置文件配置
            if params.get('api-resources', None) is None:
                params['api-resources'] = {'net-accessible': 1}
            elif params['api-resources'].get('net-accessible', None) is None:
                params['api-resources']['net-accessible'] = 1
            api_params = {
                'port': params['vllm-api']['port'],
                'worker-host': worker_ip,
                'worker-port': worker_port,
                'config-file': params['config-file'],
                'model-env': params.get('api-env', {})
            }
            if params['vllm-api']['use-proxy']:
                api_params['business'] = params['vllm-api']['business']
                api = APIProxyActor.options(resources=params['api-resources']).remote(service_id, api_params, params['api-resources'])
            else:
                api = InferAPIActor.options(resources=params['api-resources']).remote(service_id, api_params, params['api-resources'])
            start_time = time.time()
            while not _check_actor_alive(actor=api):
                if time.time()-start_time > 30:
                    update_mpdata_info(service_id, DATA_TYPE_SERVICE, status=UNENOUGH_RESOURCES, extra_infos={"error_message": "api没有足够资源部署，一般为选定集群没有网络可用节点", "error_actor_id_type": "api"})
                    ray.kill(api)
                    api = None
                    return
                time.sleep(2)
            api_ip, api_port = ray_start_infer_actor(api)
            api_actor_id = _get_actor_id(api)
            actor_infos[api_actor_id] = api_params
            update_mpdata_info(service_id, DATA_TYPE_SERVICE, api_actor_id=api_actor_id, add_running_actor_id=api_actor_id)
            if not wait_actor_start_with_timeout(api, api_ip, api_port, 60):
                error_log = get_actor_log({"actor_id": api_actor_id, "length": 100, "log_type": "err"})
                update_mpdata_info(service_id, DATA_TYPE_SERVICE, status=ERROR, extra_infos={"error_message": "api启动时间过长可能存在问题，详见api启动日志", "error_actor_id": api_actor_id, "error_actor_id_type": "api", "error_log": error_log})
                return
        else:
            api_ip, api_port = params['vllm-api']['host'], params['vllm-api']['port']
        
        start_time = service_instance.service_create_time
        close_time = int(t) if (t := params.get('close_time', 24)) is not None  else 24
        close_time = close_time * 3600
        services_info = {
            "status": RUNNING,
            "worker_ip": worker_ip,
            "worker_port": worker_port,
            "api_ip": api_ip,
            "api_port": api_port,
            "user_tag": params.get("user-tag", "system"),
            "actor_infos": actor_infos,
            "description": params.get('description', "无"),
            "close_time": close_time,
            "start_time": start_time,
        }
        update_mpdata_info(service_id, DATA_TYPE_SERVICE, status=RUNNING, extra_infos={"services_info": services_info})

        while True:
            if time.time()-start_time > close_time:
                print(f"Service_id {service_id} have Exceeded expected time, force stop!")
                break
            if mpdata_status(service_id, DATA_TYPE_SERVICE) == FORCE_STOPPING:
                print(f"Service_id {service_id} force stopping !")
                break
            time.sleep(30)
    except Exception as e:
        print(e)
    finally:
        ## 回收
        if params['start-worker'] and worker is not None:
            ray.get(worker.stop.remote())
        if params['start-api'] and api is not None:
            ray.get(api.stop.remote())
        if mpdata_status(service_id, DATA_TYPE_SERVICE) != ERROR:
            update_mpdata_info(service_id, DATA_TYPE_SERVICE, status=STOPPED)
            service_instance.update(service_id=service_id, service_status=SERVICE_STOPPED)
        ray.shutdown()

def ray_start_infer_actor(actor):
    obj_ref = actor.start.remote()
    ray.get(obj_ref)
    time.sleep(10) # 等待10s，等待脚本启动
    ip, port = ray.get(actor.get_node_ip_port.remote())
    return ip, port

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