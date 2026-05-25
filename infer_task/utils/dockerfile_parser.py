import os
from dockerfile_parse import DockerfileParser

def get_docker_file_envs(file_path):
    dfp = DockerfileParser(path=file_path)
    envs = dfp.envs
    if envs is None:
        return {}
    return envs

def convert_docker_envs_to_infer_params(envs: dict, docker_path: str)->list[dict, dict]:
    base_path, _ = os.path.split(docker_path)
    result = {}
    infer_envs = {}
    for env_k, env_v in envs.items():
        # 保存环境变量
        if env_k != 'PYTHONPATH':
            ## pythonpath 不生效，指定优先；否者使用项目中设定的Fastchat
            infer_envs[env_k] = env_v
        
        # 转换环境变量到启动参数或可识别环境变量
        if env_k == 'INFER_MODEL_ID':
            result['served-model-name'] = env_v
        elif env_k == 'INFER_MODEL_MAX_LEN':
            result['max-model-len'] = env_v
        elif env_k == 'INFER_TP_SIZE':
            result['num-gpus'] = env_v
        elif env_k == 'INFER_MODEL_MAX_NUM_SEQS':
            result['max-num-seqs'] = env_v
        elif env_k == 'INFER_GPU_MEMORY_UTILIZATION':
            result['gpu-memory-utilization'] = env_v
        elif env_k == 'INFER_VLLM_ATTENTION_BACKEND':
            infer_envs['VLLM_ATTENTION_BACKEND'] = env_v
        elif env_k == 'INFER_ENABLE_VLLM_V1':
            if env_v == '1':
                infer_envs['VLLM_USE_V1'] = '1'
                infer_envs['VLLM_ENABLE_V1_MULTIPROCESSING'] = '1'
                infer_envs['VLLM_WORKER_MULTIPROC_METHOD'] = 'spawn'
            else:
                infer_envs['VLLM_USE_V1'] = '0'
        elif env_k == 'INFER_ENABLE_APC' and env_v == '1':
            result['enable-prefix-caching'] = True
        elif env_k == 'INFER_ENABLE_CP' and env_v == '1':
            result['enable-chunked-prefill'] = True
        elif env_k == 'INFER_ENABLE_LORA' and env_v == '1':
            result['enable-lora'] = True
        elif env_k == 'INFER_CP_MAX_NUM_BATCHED_TOKENS':
            if envs.get('INFER_ENABLE_CP', '0') == '1': # 需要判断是否启用cp，如果不启用则不设置否则会报错
                result['max-num-batched-tokens'] = env_v
        elif env_k == 'INFER_LORA_MAX_LORA_RANK':
            result['max-lora-rank'] = env_v
        elif env_k == 'INFER_LORA_MAX_LORAS':
            result['max-loras'] = env_v
        elif env_k == 'INFER_LORA_ADAPTER_NAMES':
            result['adapter-names'] = env_v
        elif env_k == 'INFER_LORA_PATHS':
            result['lora-paths'] = env_v
        elif env_k == 'INFER_MULTI_TOKEN_STEPS':
            result['multi-token-steps'] = env_v
        elif env_k == 'INFER_QUANTIZATION':
            result['quantization'] = env_v
        elif env_k == 'INFER_KV_CACHE_DTYPE':
            result['kv-cache-dtype'] = env_v
        elif env_k == 'INFER_LOGGING_FORMAT_JSON':
            infer_envs['ZLOG_LOGGING_FORMAT_JSON'] = env_v
        elif env_k == 'INFER_LMCACHE_CONFIG_PATH' and env_v != "":
            if not os.path.exists(env_v):
                file_name = os.path.basename(env_v)
                new_path = os.path.join(base_path, file_name)
                if os.path.exists(new_path):
                    infer_envs['LMCACHE_CONFIG_FILE'] = new_path
                else:
                    raise Exception(f"LMCACHE_CONFIG_FILE {env_v} not exists, try use docker base path {new_path} not exists")
            else:
                infer_envs['LMCACHE_CONFIG_FILE'] = env_v
            infer_envs['LMCACHE_USE_EXPERIMENTAL'] = "True"
            if envs.get('INFER_ENABLE_VLLM_V1', None) == '1' or envs.get('VLLM_USE_V1', '1'):
                result['kv-transfer-config'] = '{\"kv_connector\":\"LMCacheConnectorV1\",\"kv_role\":\"kv_both\"}'
            else:
                result['kv-transfer-config'] = '{\"kv_connector\":\"LMCacheConnector\",\"kv_role\":\"kv_both\"}'

        elif env_k == 'INFER_ENABLE_REASONING' and env_v == '1':
            result['enable-reasoning'] = True
        elif env_k == 'INFER_REASONING_PARSER':
            result['reasoning-parser'] = env_v
            
    return result, infer_envs