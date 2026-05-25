from dataclasses import dataclass
from typing import Dict, Optional
import os
from vllm.entrypoints.openai.serving_models import LoRAModulePath
import re

@dataclass
class LoRAConfigResult:
    """LoRA 配置解析结果"""
    # 给 VLLMWorker 使用：{adapter_name: (adapter_id, lora_path)}
    _adapters_dict: Dict[str, tuple]
    
    # 给 vLLM 原生接口使用
    _lora_modules: list[LoRAModulePath]

    @property
    def lora_modules_for_vllm_serve(self) -> list[LoRAModulePath]:
        return self._lora_modules

    @property
    def adapters_dict_for_vllm_worker(self) -> Dict[str, tuple]:
        return self._adapters_dict

def validate_and_parse_lora_config(
    adapter_names: str,
    lora_paths: str,
    served_model: str
) -> Optional[LoRAConfigResult]:
    if not (adapter_names and lora_paths and served_model):
        raise ValueError(
            f"adapter_names, lora_paths and served_model cannot be empty. "
            f"Got adapter_names='{adapter_names}', lora_paths='{lora_paths}', served_model='{served_model}'"
        )
    
    adapter_names_list = [name.strip() for name in adapter_names.split(",") if name.strip()]
    lora_paths_list = [path.strip() for path in lora_paths.split(",") if path.strip()]
    
    if len(adapter_names_list) == 0:
        raise ValueError(
            f"adapter_names cannot be empty. "
            f"Got {len(adapter_names_list)} adapter names"
        )

    if len(adapter_names_list) != len(lora_paths_list):
        raise ValueError(
            f"adapter_names and lora_paths must have the same number of elements. "
            f"Got {len(adapter_names_list)} adapter names and {len(lora_paths_list)} paths"
        )
    
    adapters_dict: Dict[str, tuple] = {}
    lora_modules: list[LoRAModulePath] = []
    
    for idx, (adapter_name, lora_path) in enumerate(zip(adapter_names_list, lora_paths_list)):
        if not adapter_name or not lora_path:
            raise ValueError(
                f"adapter_name and lora_path cannot be empty. "
                f"Got adapter_name='{adapter_name}', lora_path='{lora_path}'"
            )

        #check path exists 
        if not os.path.exists(lora_path):
            raise ValueError(
                f"lora_path does not exist. "
                f"Got lora_path='{lora_path}'"
            )
        
        adapter_id = idx + 1  # adapter_id must > 0
        
        # 构建 VLLMWorker 使用的字典
        adapters_dict[adapter_name] = (adapter_id, lora_path)
        
        # 构建 vLLM 原生接口使用的列表
        lora_modules.append(LoRAModulePath(name=adapter_name, path=lora_path, base_model_name=served_model))
    
    return LoRAConfigResult(
        _adapters_dict=adapters_dict,
        _lora_modules=lora_modules
    )


BASE64_IMAGE_DATA_URL_RE = re.compile(r"^data:image/[^;]+;base64,", re.IGNORECASE)

def truncate_long_base64_url(url: str, max_length: int = 100) -> str:
    """截断过长的 base64 URL"""
    match = BASE64_IMAGE_DATA_URL_RE.match(url)
    if not match:
        return url

    prefix = match.group(0)
    base64_string = url[match.end():]
    if len(base64_string) > max_length:
        base64_string = base64_string[:max_length]

    return prefix + base64_string