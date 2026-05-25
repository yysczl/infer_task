import copy
from mpcomm.operator import mpdata_extra_infos
from mpcomm.common import DATA_TYPE_SERVICE
from utils.globals import global_config_origin
from utils.param import serialize_params_to_args
from utils.http_convert import add_http_prefix
from utils.logger import logger

'''
旧版本参数处理：需要传入特定service-id和参数，会逐步废弃
新版本参数：
eval-type：vllm/api。vllm会使用vllm作为backend，api会调用openapi接口作为backend
eval-params：eval相关参数，详细参数见vllm_evaluation_params和api_evaluation_params
'''
def process_params2cmd(body_json) -> list[str]:
    # FIXME: 兼容剔除非必要参数，后续删除
    body_json.pop("task-type", None)
    body_json.pop("resources", None)
    body_json.pop("envs", None)

    # 新版本通过传入参数判断版本
    evaluation_type = body_json.get("eval-type", None)
    if evaluation_type == "vllm":
        return vllm_evaluation_params(body_json)
    elif evaluation_type == "api":
        return api_evaluation_params(body_json)
    
    logger.warning("evaluation type not specified, 使用旧版本参数处理")
    # FIXME: 旧版本，逐步移除
    service_id = body_json.get("service-id", None)
    if service_id is None:
        return None
    body_json.pop("service-id")
    service_info = mpdata_extra_infos(service_id, DATA_TYPE_SERVICE).get('services_info', None)
    if service_info is None:
        return None

    eval_config = copy.deepcopy(global_config_origin.default_eval_config)
    for k, v in body_json.items():
        if isinstance(v, dict):
            for k1, v1 in v.items():
                eval_config[k][k1] = v1
        else:
            eval_config[k] = v

    eval_config['model_args']['base_url'] = "htt"+f"p://{service_info.get("api_ip")}:{service_info.get("api_port")}{eval_config['endpoint']}"
    eval_config.pop('endpoint')
    eval_args = serialize_params_to_args(eval_config)
    arg = " ".join(eval_args)
    cmd = ['bash', "tasks/evaluation/evaluation.sh", arg]
    return cmd

'''
vllm backend example:
# lm_eval --model vllm --model_args pretrained=${model_dir},add_bos_token=True,gpu_memory_utilization=0.9,tensor_parallel_size=2 \
#     --batch_size auto --max_batch_size 8 --limit 200 \
#     --task gsm8k --num_fewshot=5
'''
def vllm_evaluation_params(body_json) -> list[str]:
    eval_params = body_json.get("eval-params", {}).copy()
    eval_params['model'] = "vllm"
    eval_args = serialize_params_to_args(eval_params)
    arg = " ".join(eval_args)
    cmd = ['bash', "tasks/evaluation/evaluation.sh", arg]
    return cmd

'''
api backend example:
# lm_eval --model openai --model_args api_key=${api_key},model_name=${model_name},temperature=0.2,max_tokens=1024 \
#     --batch_size auto --max_batch_size 8 --limit 200 \
#     --task gsm8k --num_fewshot=5
注意：解析不会替换placehoder，placeholder均为上游逻辑由上游完成
'''
def api_evaluation_params(body_json) -> list[str]:
    eval_config = copy.deepcopy(global_config_origin.default_eval_config)
    eval_params = body_json.get("eval-params", {}).copy()

    for k, v in eval_params.items():
        if isinstance(v, dict):
            for k1, v1 in v.items():
                eval_config[k][k1] = v1
        else:
            eval_config[k] = v

    api_ip = eval_config.pop("host", None)
    api_port = eval_config.pop("port", None)
    endpoint = eval_config.pop("endpoint", None)
    eval_config['model_args']['base_url'] = add_http_prefix(f"{api_ip}:{api_port}{endpoint}")
    eval_args = serialize_params_to_args(eval_config)
    arg = " ".join(eval_args)
    cmd = ['bash', "tasks/evaluation/evaluation.sh", arg]
    return cmd
