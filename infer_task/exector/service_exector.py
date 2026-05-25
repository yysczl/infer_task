import copy
import time
import asyncio
import uuid
from mpcomm.operator import empty_mpdata_factory, mpdata_status, mpdata, update_mpdata_info, remove_mpdata, mpdata_extra_infos
from utils.param import check_vllm_worker_params
from scheduler.service_scheduler import start_infer_api_and_worker
from scheduler.common import multiprocessing_common, save_process_info
from mpcomm.common import INIT, RUNNING, STOPPED, ERROR, FORCE_STOPPING, UNENOUGH_RESOURCES, DATA_TYPE_SERVICE
from utils.globals import global_config_origin
from utils.resources import get_service_basic_resources
from services.service import Service, SERVICE_INIT, SERVICE_RUNNING, SERVICE_FAILED
from db.rds.models.busi_instance_model import BUSI_TYPE_SERVICE
from db.rds.busi_db_operation import delete_busi_instance

service_target_func = start_infer_api_and_worker


# start_service_backend支持两种参数
# {"replay": true, "service_json": "json_str"}
# # {"start-worker": xxx, "start_api": xxx, "vllm-worker": "json_str", ....}
async def start_service_backend(body_json: dict):
    service_ins, err_message = prepare_service_params(body_json=body_json)
    if service_ins is None:
        update_mpdata_info(err_message.get("service_id"), DATA_TYPE_SERVICE, status = ERROR, extra_infos = {"error_message": err_message.get("error_message")})
        return err_message
    process = multiprocessing_common(service_target_func, [service_ins])
    save_process_info(BUSI_TYPE_SERVICE, service_ins.service_id, process)
    service_status = await post_process_service(service_ins)
    return service_status


async def stop_service_backend(service_id, is_remove_mpdata = True):
    service_status = mpdata_status(service_id, DATA_TYPE_SERVICE)
    if service_status not in [RUNNING, INIT, FORCE_STOPPING]:
        if is_remove_mpdata:
            remove_mpdata(service_id, DATA_TYPE_SERVICE)
            delete_busi_instance(service_id, BUSI_TYPE_SERVICE)
        return {"status": "success"}
    if service_status == FORCE_STOPPING:
        return {"status": "failed", "result": {"message": "service is stopping, pls not repeat stopping"}}
    update_mpdata_info(service_id, DATA_TYPE_SERVICE, status=FORCE_STOPPING)
    await asyncio.sleep(1)
    while True:
        if mpdata_status(service_id, DATA_TYPE_SERVICE) == STOPPED:
            break
        await asyncio.sleep(3)
    if is_remove_mpdata:
        remove_mpdata(service_id, DATA_TYPE_SERVICE)
        delete_busi_instance(service_id, BUSI_TYPE_SERVICE)
    return {"status": "success"}

def prepare_service_params(body_json: dict, default_service_id: str = None)->tuple[Service, str]:
    # 重放实例
    if body_json.get('replay', False):
        service_ins = Service.replay(body_json.get('service_json', ''))
        empty_mpdata_factory(service_ins.service_id, DATA_TYPE_SERVICE)
        return service_ins, None
    
    service_id = default_service_id
    if service_id is None:
        service_id = str(uuid.uuid4())
    # 初始化进程通信
    empty_mpdata_factory(service_id, DATA_TYPE_SERVICE)
    start_time = time.time()
    close_time = int(t) if (t := body_json.get('close_time', 24)) is not None  else 24
    close_time = close_time * 3600
    services_info = {
        "user_tag": body_json.get("user-tag", "system"),
        "description": body_json.get('description', "无"),
        "close_time": close_time,
        "start_time": start_time
    }
    update_mpdata_info(service_id, DATA_TYPE_SERVICE, status = INIT, extra_infos={"services_info": services_info})

    service_config = copy.deepcopy(global_config_origin.default_service_config)
    for k, v in body_json.items():
        service_config[k] = v
    
    user_tag = body_json.get('user-tag', "system")
    if not service_config['start-worker'] and not service_config['start-api'] and user_tag != 'system':
        return None, {"service_id": service_id, "error_message": "you must start one of api and worker"}
    
    if service_config['start-worker'] and service_config.get('vllm-worker', None) is None:
        return None, {"service_id": service_id, "error_message": "you must offer vllm-worker config to start worker"}
    
    if not service_config['start-worker'] and (len(service_config['worker-host'])==0 and service_config['worker-port']<=0):
        return None, {"service_id": service_id, "error_message": "pls offer worker host and port when you do not want start worker"}
    
    if service_config['vllm-api'].get('use-proxy', False) and not service_config['vllm-api'].get('business', None):
        return None, {"service_id": service_id, "error_message": "you must offer business when you use api proxy"}

    worker_resources = service_config.get('worker-resources', {}) | get_service_basic_resources("worker")
    api_resources = service_config.get('api-resources', {}) | get_service_basic_resources("api")

    params = {
        'start-worker': service_config.get('start-worker', True),
        'start-api': service_config.get('start-api', True),
        'api-resources': api_resources,
        'worker-resources': worker_resources,
        'config-file': service_config.get('config-file', None),
        'user-tag': user_tag,
        'close_time': body_json.get('close_time', None),
        'description': body_json.get('description', None),
    }
    if service_config['start-worker']:
        is_custom_worker = body_json.get('use-custom-worker', False)
        if is_custom_worker:
            body_json['vllm-worker']['model-env']['DOCKERFILE_PATH'] = f"{body_json['vllm-worker']['worker-path']}/Dockerfile"
            params['vllm-worker'] = body_json['vllm-worker']
        else:
            vllm_worker_config = copy.deepcopy(global_config_origin.default_vllm_worker_config)
            for k, v in body_json['vllm-worker'].items():
                if k == 'model-env':
                    for envk, envv in v.items():
                        vllm_worker_config[k][envk] = envv
                else:
                    vllm_worker_config[k] = v
            params['vllm-worker'] = vllm_worker_config
        if not check_vllm_worker_params(is_custom_worker, params['vllm-worker']):
            return None, {"service_id": service_id, "error_message": "served-model-name or model-path or worker-path is required"}
    else:
        params['vllm-worker'] = {
            'host': body_json.get('worker-host', ""),
            'port': body_json.get('worker-port', -1),
        }
    
    if service_config['start-api']:
        params['api-env'] = service_config.get('api-env', {})
        params['vllm-api'] = body_json['vllm-api']
    else:
        params['vllm-api'] = {
            'host': body_json.get('api-host', ""),
            'port': body_json.get('api-port', -1),
        }
    
    service_instance = Service()
    service_instance.update(service_id=service_id, 
                            user_tag=body_json.get('user-tag', "system"), 
                            service_status=SERVICE_INIT, service_params=params)
    return service_instance, None

async def post_process_service(service_ins):
    service_id = service_ins.service_id
    start_time = time.time()
    process_status = INIT
    while time.time()-start_time < 60*10:
        process_status = mpdata_status(service_id, DATA_TYPE_SERVICE)
        if process_status != INIT:
            break
        await asyncio.sleep(10)
    service_mpdata = mpdata(service_id, DATA_TYPE_SERVICE)
    if process_status == UNENOUGH_RESOURCES:
        service_ins.update(service_status=SERVICE_FAILED)
        return {"status": "failed", "result": {"service_id": service_id, "message": service_mpdata.extra_infos.get("error_message")}}
    if process_status != RUNNING:
        service_ins.update(service_status=SERVICE_FAILED)
        error_log = service_mpdata.extra_infos.get("error_log", "")
        return {"status": "failed", "result": {"service_id": service_id, "message": service_mpdata.extra_infos.get("error_message"), "log": error_log}}
    # 更新服务启动数据
    update_params_info(service_ins)
    service_ins.update(service_status=SERVICE_RUNNING, service_result={"service_id": service_id, "service": service_mpdata.extra_infos.get("services_info", {}), 
                                            "api_actor_ids": service_mpdata.api_service_actor_ids, "worker_actor_ids": service_mpdata.worker_service_actor_ids})
    return {"status": "success", "result": service_ins.service_result}

def update_params_info(service_ins):
    services_info = mpdata_extra_infos(service_ins.service_id, DATA_TYPE_SERVICE).get("services_info", {})
    service_ins.service_params['vllm-worker'] = service_ins.service_params.get('vllm-worker', {}) | { "port": services_info.get("worker_port", None) }
    service_ins.service_params['vllm-api'] = service_ins.service_params.get('vllm-api', {}) | { "port": services_info.get("api_port", None) }
