import os
import argparse
import shutil
import json
import importlib
import subprocess
from custom_datasets import generate_dataset
from packaging import version
from recipes import init_recipes, recipe_diagnoser

import llmcompressor
from llmcompressor.utils import dispatch_for_generation
from llmcompressor import oneshot
from loguru import logger
from transformers import AutoTokenizer, AutoConfig, AutoProcessor


# Parse command line arguments
def parse_args():
    parser = argparse.ArgumentParser(description='Quantize model KV cache to FP8')
    parser.add_argument('--model-dir', type=str, required=True, help='Path to the model or model identifier from huggingface.co/models')
    # parser.add_argument('--output-dir', type=str, required=True, help='Directory to save the quantized model')
    parser.add_argument('--quantization', type=str, choices=['fp8', 'nvfp4'], default='fp8',
                       help='Quantization recipe to use: fp8nvfp4')
    parser.add_argument('--max-model-len', type=int, required=True, default=4096,
                       help='Maximum sequence length for the model')
    parser.add_argument('--clean-output-dir', action='store_true', help='Clean the output directory before quantization')
    parser.add_argument('--calibrate-moe-context', action='store_true', default=None,
                       help='Enable calibration context for MoE models (default: None)')
    parser.add_argument('--use-dynamic', action='store_true', default=False,
                       help='Enable dynamic quantization (default: False)')
    parser.add_argument('--use-fp8kv', action='store_true', default=True,
                       help='Enable quantization for KV cache (default: True)')
    return parser.parse_args()


# Load model using the correct class based on config.architectures
# This ensures proper weight names for vLLM compatibility
# (AutoModel loads base models with different weight prefixes than task-specific models)
def load_model_by_architecture(model_id, **kwargs):
    """
    根据 config.json 中的 architectures 动态加载正确的模型类

    这样做的原因：
    - AutoModel 会加载基模型 (如 Qwen3VLMoeModel)，权重键名没有 model. 前缀
    - 任务模型 (如 Qwen3VLMoeForConditionalGeneration) 权重键名有 model. 前缀
    - vLLM 期望的是任务模型的权重格式
    """
    config = AutoConfig.from_pretrained(model_id, trust_remote_code=True)

    if not hasattr(config, 'architectures') or not config.architectures:
        raise ValueError(f"No architectures found in config for {model_id}")

    architecture = config.architectures[0]  # 如 "Qwen3VLMoeForConditionalGeneration"
    model_type = config.model_type          # 如 "qwen3_vl_moe"

    logger.info(f"Loading model: architecture={architecture}, model_type={model_type}")

    # 动态导入模型类（只导入需要的模块，不是整个 transformers）
    module = importlib.import_module(f"transformers.models.{model_type}")
    model_class = getattr(module, architecture)

    return model_class.from_pretrained(model_id, config=config, **kwargs)


def get_vl_processor(mode_dir):
    # 尝试加载 Processor（多模态模型需要，纯文本模型没有）
    processor = None
    try:
        processor = AutoProcessor.from_pretrained(mode_dir, trust_remote_code=True)
        logger.info("Loaded processor for multimodal model")
    except Exception:
        logger.info("No processor found (text-only model)")
    return processor

def is_moe_model(model):
    return "moe" in model.config.model_type.lower()

def make_output_dir(mode_dir, model_name_suffix, clean_output_dir):
    assert isinstance(model_name_suffix, str) and model_name_suffix != ""
    output_dir = mode_dir + "_" + model_name_suffix
    print(f"Output directory: {output_dir}")
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    # Clean output directory if specified
    if clean_output_dir:
        print(f"Cleaning output directory: {output_dir}")
        shutil.rmtree(output_dir)
    return output_dir

def execute_quantization_and_save_model(
    model_dir,
    model,
    ds,
    recipe,
    output_dir,
    max_seq_length,
    num_calibration_samples,
    moe_calibrate_all_experts,
):
    if moe_calibrate_all_experts:
        if version.parse(llmcompressor.__version__) >= version.parse("0.9.0"):
            # moe_calibrate_all_experts is supported in llmcompressor v0.9.0, see: https://github.com/vllm-project/llm-compressor/pull/1851
            oneshot(
                model=model,
                dataset=ds,
                recipe=recipe,
                max_seq_length=max_seq_length,
                num_calibration_samples=num_calibration_samples,
                moe_calibrate_all_experts=moe_calibrate_all_experts,
                trust_remote_code_model=True,
            )
        else:
            oneshot(
                model=model,
                dataset=ds,
                recipe=recipe,
                max_seq_length=max_seq_length,
                num_calibration_samples=num_calibration_samples,
                calibrate_moe_context=moe_calibrate_all_experts,
                trust_remote_code_model=True,
            )
    else:
        oneshot(
            model=model,
            dataset=ds,
            recipe=recipe,
            max_seq_length=max_seq_length,
            num_calibration_samples=num_calibration_samples,
            trust_remote_code_model=True,
        )

    logger.info(
        "Running sample generation. ",
        "Note: Inference with the quantized kv_cache is not supported. ",
        "Please use vLLM for inference with the quantized kv_cache.",
    )
    print("\n\n")
    print("========== SAMPLE GENERATION ==============")
    input_ids = tokenizer("Hello my name is", return_tensors="pt").input_ids.to("cuda")
    # Confirm generations of the quantized model look sane.
    dispatch_for_generation(model)
    print("========== QUANTIZED GENERATION ==============")
    output = model.generate(input_ids, max_new_tokens=100)
    print(tokenizer.decode(output[0]))
    print("==========================================\n\n")

    # Save to disk compressed
    model.save_pretrained(output_dir, save_compressed=True)
    tokenizer.save_pretrained(output_dir)

    processor = get_vl_processor(model_dir)
    # 保存 Processor（多模态模型需要 preprocessor_config.json 等）
    if processor is not None:
        processor.save_pretrained(output_dir)
        logger.info("Saved processor config files")


def post_process(model_dir, output_dir, recipe_owner):
    model_dir = os.path.normpath(model_dir)
    output_dir = os.path.normpath(output_dir)

    # Fix vLLM 0.11.0 compatibility: remove scale_dtype/zp_dtype fields from config.json
    # 0.9.0 版本的compressed-tensors会自动给 config.json 添加 scale_dtype/zp_dtype 字段 (目前所用到的量化量化配置都不包含这个字段)，vLLM 0.11.0 版本不支持这些字段，所以需要删除
    # TODO: vllm 版本统一升级到高版本后删除该处理
    remove_scale_dtype_zp_dtype = True
    if remove_scale_dtype_zp_dtype:
        config_path = os.path.join(output_dir, "config.json")
        with open(config_path, 'r') as f:
            config = json.load(f)

        def remove_null_dtype_fields(obj):
            if isinstance(obj, dict):
                obj.pop('scale_dtype', None)
                obj.pop('zp_dtype', None)
                for v in obj.values():
                    remove_null_dtype_fields(v)
            elif isinstance(obj, list):
                for item in obj:
                    remove_null_dtype_fields(item)

        remove_null_dtype_fields(config)
        with open(config_path, 'w') as f:
            json.dump(config, f, indent=2)
        logger.info("Removed scale_dtype/zp_dtype from config.json for vLLM compatibility")

    # cp tokenizer.config
    shutil.copy(os.path.join(model_dir, "tokenizer_config.json"), output_dir)

    # md5 generation
    parent_dir = os.path.abspath(os.path.join(model_dir, os.pardir))
    model_base = os.path.basename(model_dir)
    output_base = os.path.basename(output_dir)
    cmd = (
        f"cd {parent_dir} && find {model_base} {output_base} "
        "-type f | sort | xargs md5sum > md5sums.txt"
    )
    subprocess.run(cmd, shell=True, check=True)

    # generate quant_config
    with open(os.path.join(parent_dir, "quant_config.json"), "w") as f:
        json.dump(
            {
                "model_dir": model_dir,
                "output_dir": output_dir,
                "recipe_name": recipe_owner.recipe_name(),
            },
            f,
            indent=2,
        )

def validate_chat_template(model_dir):
    chat_template_file = os.path.join(model_dir, "chat_template.jinja")
    if not os.path.exists(chat_template_file):
        current_dir = os.path.dirname(os.path.abspath(__file__))
        shutil.copy2(os.path.join(current_dir, 'default_chat_template.jinja'), chat_template_file)
    

# quantization process
try:

    # init config
    args = parse_args()
    os.environ['WANDB_MODE'] = 'offline'
    NUM_CALIBRATION_SAMPLES = 512
    init_recipes()
    validate_chat_template(args.model_dir)
    print(f"llmcompressor version: {llmcompressor.__version__}")

    # load model & tokenizer
    model = load_model_by_architecture(
        args.model_dir,
        # device_map="balanced",
        dtype="auto",
        trust_remote_code=True,
    )
    tokenizer = AutoTokenizer.from_pretrained(args.model_dir, trust_remote_code=True)

    # correct config use model config
    # moe context
    calibrate_moe_context = True if (args.calibrate_moe_context is None or args.calibrate_moe_context) and is_moe_model(model) else False

    # datasets
    ds = generate_dataset(model.config.model_type, model_len=args.max_model_len, tokenizer=tokenizer, specified_dataset_id=None)

    # get recipe & output dir
    recipe_owner = recipe_diagnoser(model.config.model_type, args.quantization, use_dynamic=args.use_dynamic)
    recipe = recipe_owner.get_recipe(use_fp8kv=args.use_fp8kv)
    output_dir = make_output_dir(args.model_dir, recipe_owner.model_suffix(), args.clean_output_dir)

    print(f"Quantization Configuration: recipe_owner: {recipe_owner.recipe_name()}: recipe: {recipe}, output_dir: {output_dir}, moe_calibrate_all_experts: {calibrate_moe_context}\n")
    print("Start Quantization....")

    # quantize
    execute_quantization_and_save_model(
        args.model_dir,
        model,
        ds,
        recipe,
        output_dir,
        max_seq_length=args.max_model_len,
        num_calibration_samples=NUM_CALIBRATION_SAMPLES,
        moe_calibrate_all_experts=calibrate_moe_context,
    )

    # post process
    post_process(args.model_dir, output_dir, recipe_owner)

except Exception as e:
    # catch exception
    print(f"Error occured in quantization: {e}")
    exit(1)

# print("========== ORIGINAL GENERATION ==============")
# model_original = load_model_by_architecture(
#     MODEL_ID,
#     # device_map="balanced",
#     torch_dtype="auto",
#     trust_remote_code=True,
# )
# dispatch_for_generation(model_original)
# output_original = model_original.generate(input_ids, max_new_tokens=100)
# print(tokenizer.decode(output_original[0]))
# print("==========================================\n\n")
