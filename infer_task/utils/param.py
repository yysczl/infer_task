import os
from urllib.parse import urlparse

benchmark_required_field = ['dataset-name', 'model', 'tokenizer']
vllm_worker_required_field = ['served-model-name', 'model-path']
custom_vllm_worker_required_field = ['worker-path', 'model-path']

def check_benchmark_params(params: dict[str, any])->bool:
    for fld in benchmark_required_field:
        val = params.get(fld, None)
        if val == 'unknown' or val is None:
            return False
    return True

def check_vllm_worker_params(is_custom_worker: bool, params: dict[str, any])->bool:
    required_fields = custom_vllm_worker_required_field if is_custom_worker else vllm_worker_required_field
    for fld in required_fields:
        val = params.get(fld, None)
        if val == 'unknown' or val is None:
            return False
    return True


def merge_benchmark_params(params: dict[str, any])->dict[str, any]:
    if params['model'] != 'unknown' and params['tokenizer'] == 'unknown':
        params['tokenizer'] = params['model']
    elif params['model'] == 'unknown' and params['tokenizer'] != 'unknown':
        params['model'] = params['tokenizer']
    return params

def serialize_params_to_args(data)->list[str]:
    """
    将字典序列化为命令行参数形式的字符串。
    
    规则：
    - 如果值是字符串或数字，则格式为: --key value
    - 如果值是布尔类型且为 True,则仅保留: --key
    - 如果值是布尔类型且为 False,则忽略该键值对
    
    :param data: 输入字典
    :return: 序列化后的字符串
    """
    args = []
    
    for key, value in data.items():
        if isinstance(value, bool):
            if value:  # 只有当布尔值为 True 时才保留键
                args.append(f"--{key}")
        elif isinstance(value, dict):
            sub_args = []
            for k, v in value.items():
                sub_args.append(f"{k}={v}")
            args.append(f"--{key}")
            args.append(",".join(sub_args))
        else:
            # 确保值被正确转换为字符串
            args.append(f"--{key}")
            if key == "goodput" or key == "lora-modules":
                for val in value.split():
                    args.append(f"{val}")
            else:
                args.append(f"{value}")
    
    return args

# 提取git地址中最后一个字段作为本地目录名
def extract_last_segment(url):
    """智能提取Git仓库地址的最后一个有效路径段"""
    # 规范处理URL末尾的斜杠
    cleaned_url = url.rstrip('/')
    
    # 解析URL路径部分
    parsed = urlparse(cleaned_url)
    path = parsed.path
    
    # 分割路径并过滤空字符串
    path_segments = [segment for segment in path.split('/') if segment]
    
    # 获取最后一个有效路径段
    return path_segments[-1] if path_segments else None
