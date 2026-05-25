import argparse
import os
import shutil
from datasets import load_dataset
from transformers import AutoTokenizer
from auto_fp8 import AutoFP8ForCausalLM, BaseQuantizeConfig
import sys

try:
    # Parse command-line arguments
    parser = argparse.ArgumentParser(description='VLLM AutoFP8 Quantization')
    parser.add_argument('--model-dir', type=str, required=True, help='Directory containing the pretrained model')
    parser.add_argument('--output-dir', type=str, required=True, help='Directory to save the quantized model')
    parser.add_argument('--clean-output-dir', action='store_true', help='Clean the output directory before quantization')
    args = parser.parse_args()

    pretrained_model_dir = args.model_dir.rstrip("/")
    quantized_model_dir = args.output_dir.rstrip("/")

    # Clean output directory if specified
    if args.clean_output_dir and os.path.exists(quantized_model_dir):
        print(f"Cleaning output directory: {quantized_model_dir}")
        shutil.rmtree(quantized_model_dir)

    tokenizer = AutoTokenizer.from_pretrained(pretrained_model_dir, use_fast=True, trust_remote_code=True)
    tokenizer.pad_token = tokenizer.eos_token

    # Load and tokenize 512 dataset samples for calibration of activation scales
    dataset="mgoin/ultrachat_2k"
    dataset = "HuggingFaceH4/ultrachat_200k"
    print(f"loading dataset for calibration: {dataset}")
    ds = load_dataset(dataset, split="train_sft").select(range(512))
    examples = [tokenizer.apply_chat_template(batch["messages"], tokenize=False) for batch in ds]
    # XXX 新版本 transformers 增加了 chat_template 参数，最好使用 pip install transformers==4.43.3（vllm 0.5.5 要求版本: transformers >= 4.43.2）
    # see: https://github.com/vllm-project/vllm/blob/v0.5.5/requirements-common.txt
    # see:
    # examples = [tokenizer.apply_chat_template(batch["messages"], tokenize=False, chat_template="") for batch in ds]
    examples = tokenizer(examples, padding=True, truncation=True, return_tensors="pt").to("cuda")

    # w8a8+kv
    # Define quantization config with static activation scales
    quantize_config = BaseQuantizeConfig(
        quant_method="fp8",
        activation_scheme="static",
        kv_cache_quant_targets=("k_proj", "v_proj"),
    )

    print(f"pretrained_model: {pretrained_model_dir}, quantized_model: {quantized_model_dir}, quantize_config: {quantize_config}")

    # Load the model, quantize, and save checkpoint
    model = AutoFP8ForCausalLM.from_pretrained(pretrained_model_dir, quantize_config, trust_remote_code=True)
    model.quantize(examples)
    # Save the quantized model
    model.save_quantized(quantized_model_dir)
except Exception as e:
        print(e, file=sys.stderr)
        exit(17)