from llmcompressor.modifiers.quantization import QuantizationModifier
from compressed_tensors.quantization import (
    QuantizationArgs,
    QuantizationType,
    QuantizationStrategy,
)

class QuantizationRecipeOwner:
    """
    Quantization recipe 描述模型量化的配置
        recipe_name(): 返回 recipe 名称
        get_recipe(use_fp8kv): 根据是否配置获取 recipe，use_fp8kv判断是否返回kv fp8的配置
        model_suffix(): 模型后缀
    """
    def __init__(self, name, recipe, recipe_fp8kv, model_suffix=None):
        self.name = name
        self.recipe: str | QuantizationModifier = recipe
        self.recipe_fp8kv: str | QuantizationModifier = recipe_fp8kv
        self._model_suffix = model_suffix
    
    def recipe_name(self):
        return self.name
    
    def get_recipe(self, use_fp8kv=True):
        if use_fp8kv and self.recipe_fp8kv:
            return self.recipe_fp8kv
        return self.recipe
    
    def model_suffix(self):
        assert self._model_suffix is not None
        return self._model_suffix


_recipes: dict[str, QuantizationRecipeOwner] = {} 

def init_recipes():
    _init_recipe_fp8()
    _init_recipe_fp8_dynamic()
    _init_recipe_fp8_moe()
    _init_recipe_fp8_moe_qwen()
    _init_recipe_fp8_moe_qwen3()
    _init_recipe_fp8_vl_qwen3()
    _init_recipe_nvfp4()

def recipe_diagnoser(model_type, quant_type, use_dynamic) -> QuantizationRecipeOwner:
    
    def is_qwen(model_type):
        return "qwen" in model_type
    
    def is_qwen3(model_type):
        return "qwen3" in model_type
    
    def is_moe(model_type):
        return "moe" in model_type
    
    def is_vl(model_type):
        return "vl" in model_type
    
    model_type = model_type.lower()

    if quant_type == "nvfp4":
        return _recipes[quant_type]
    elif quant_type == "fp8":
        if use_dynamic:
            return _recipes["fp8_dynamic"]
        else:
            recipe_name = "fp8"
            # 模型结构
            if is_vl(model_type) and is_moe(model_type):
                recipe_name += "_vl_moe"
            elif is_vl(model_type):
                recipe_name += "_vl"
            elif is_moe(model_type):
                recipe_name += "_moe"
            else:
                return _recipes[recipe_name]
            
            # 模型版本
            if is_qwen3(model_type):
                recipe_name += "_qwen3"
            elif is_qwen(model_type):
                recipe_name += "_qwen"
            return _recipes[recipe_name]
        
    raise ValueError(f"{model_type}:{quant_type}:dynamic_{use_dynamic} is not supported")


def register_recipe(recipe_name, recipe, recipe_fp8_kv=None, model_suffix=None):
    '''
    Recipe registry
        recipe_name 唯一注册名称;
        recipe 量化配置，无fp8kv;
        recipe_fp8_kv 包含fp8kv的量化配置，如果没有不需要传入;
        model_suffix 生成模型所在文件夹后缀
    '''
    quant_recipe = QuantizationRecipeOwner(recipe_name, recipe, recipe_fp8_kv, model_suffix)
    _recipes[recipe_name] = quant_recipe
        

def _init_recipe_fp8():
    # Configure the quantization algorithm and scheme.
    # In this case, we:
    #   * quantize the weights to fp8 with per-tensor scales
    #   * quantize the activations to fp8 with per-tensor scales
    #   * quantize the kv cache to fp8 with per-tensor scales
    recipe_base_fp8 = """
    quant_stage:
        quant_modifiers:
            QuantizationModifier:
                ignore: ["lm_head"]
                config_groups:
                    group_0:
                        weights:
                            num_bits: 8
                            type: float
                            strategy: tensor
                            dynamic: false
                            symmetric: true
                        input_activations:
                            num_bits: 8
                            type: float
                            strategy: tensor
                            dynamic: false
                            symmetric: true
                        targets: ["Linear"]
    """

    recipe_base_fp8_kv = """
    quant_stage:
        quant_modifiers:
            QuantizationModifier:
                ignore: ["lm_head"]
                config_groups:
                    group_0:
                        weights:
                            num_bits: 8
                            type: float
                            strategy: tensor
                            dynamic: false
                            symmetric: true
                        input_activations:
                            num_bits: 8
                            type: float
                            strategy: tensor
                            dynamic: false
                            symmetric: true
                        targets: ["Linear"]
                kv_cache_scheme:
                    num_bits: 8
                    type: float
                    strategy: tensor
                    dynamic: false
                    symmetric: true
    """
    register_recipe("fp8", recipe_base_fp8, recipe_base_fp8_kv, "fp8_kv")

def _init_recipe_fp8_moe():
    # Configure the quantization algorithm to run.
    # since the MoE gate layers are sensitive to quantization, we add them to the ignore
    # list so they remain at full precision
    recipe_fp8_moe = QuantizationModifier(
        scheme="FP8",
        targets="Linear",
        ignore=[
            "lm_head",
            "re:.*block_sparse_moe.gate",  # does not quantize well
        ],
    )
    register_recipe("fp8_moe", recipe_fp8_moe, None, "fp8_moe")

def _init_recipe_fp8_moe_qwen():
    # see https://huggingface.co/Qwen/Qwen3-30B-A3B-Instruct-2507-FP8/blob/main/config.json
    recipe_fp8_moe_qwen = QuantizationModifier(
        scheme="FP8",
        targets="Linear",
        ignore=[
            "lm_head",
            "re:.*mlp.gate$", "re:.*mlp.shared_expert_gate$"
        ],
    )
    register_recipe("fp8_moe_qwen", recipe_fp8_moe_qwen, None, "fp8_moe")

def _init_recipe_fp8_moe_qwen3():
    # see https://huggingface.co/Qwen/Qwen3-30B-A3B-Instruct-2507-FP8/blob/main/config.json
    recipe_fp8_moe_qwen3 = QuantizationModifier(
        scheme="FP8_DYNAMIC",
        targets="Linear",
        ignore=[
            "lm_head",
            "re:.*input_layernorm$", "re:.*mlp.gate$", "re:.*post_attention_layernorm$",
        ],
    )
    register_recipe("fp8_moe_qwen3", recipe_fp8_moe_qwen3, None, "fp8_moe")

def _init_recipe_fp8_dynamic():
    # Configure the quantization algorithm and scheme.
    # In this case, we:
    #   * quantize the weights to fp8 with per channel via ptq
    #   * quantize the activations to fp8 with dynamic per token
    recipe_fp8_dynamic = QuantizationModifier(
        targets="Linear", scheme="FP8_DYNAMIC", ignore=["lm_head"]
    )
    register_recipe("fp8_dynamic", recipe_fp8_dynamic, None, "fp8_dynamic")

def _init_recipe_fp8_vl_qwen3():
    #see: https://huggingface.co/Qwen/Qwen3-VL-30B-A3B-Instruct-FP8/blob/main/config.json
    recipe_fp8_vl_qwen3 = """
    quant_stage:
        quant_modifiers:
            QuantizationModifier:
                ignore:
                    - "lm_head"
                    - "re:.*mlp.gate$"
                    - "re:.*visual.*attn[.]qkv.*"
                    - "re:.*visual.*attn[.]proj.*"
                    - "re:.*visual.*attn[.]qkv_proj.*"
                    - "re:.*visual.*linear_fc[12].*"
                    - "re:.*visual.*.(deepstack_merger_list|merger).*norm.*"
                    - "re:.*visual.*[.]patch_embed[.]proj.*"
                    - "re:.*visual[.]pos_embed.*"
                config_groups:
                    group_0:
                        weights:
                            num_bits: 8
                            type: float
                            strategy: tensor
                            dynamic: false
                            symmetric: true
                        input_activations:
                            num_bits: 8
                            type: float
                            strategy: tensor
                            dynamic: true
                            symmetric: true
                        targets: ["Linear"]
    """
    register_recipe("fp8_vl_moe_qwen3", recipe_fp8_vl_qwen3, None, "fp8_vl")


def _init_recipe_nvfp4():
    # Configure the quantization algorithm and scheme.
    # In this case, we:
    #   * quantize the weights to fp4 with per group 16 via ptq
    #   * calibrate a global_scale for activations, which will be used to
    #       quantize activations to fp4 on the fly
    recipe_nvfp4 = QuantizationModifier(
        targets="Linear", scheme="NVFP4", ignore=["lm_head"]
    )

    # Configure the quantization algorithm and scheme.
    # In this case, we:
    #   * quantize the weights to fp4 with per group 16 via ptq
    #   * calibrate a global_scale for activations, which will be used to
    #       quantize activations to fp4 on the fly
    #   * quantize the kv cache to fp8 with per-tensor scales
    recipe_nvfp4_fp8kv = QuantizationModifier(
        targets="Linear", scheme="NVFP4", ignore=["lm_head"],
        kv_cache_scheme=QuantizationArgs(
            num_bits=8,
            type=QuantizationType.FLOAT,
            strategy=QuantizationStrategy.TENSOR,
            dynamic=False,
            symmetric=True,
        ),
    )
    register_recipe("nvfp4", recipe_nvfp4, None, "nvfp4")