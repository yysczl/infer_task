#!/bin/bash

set -e

# Default values
# export CUDA_VISIBLE_DEVICES=7
export HF_ENDPOINT=https://hf-mirror.com
export NCCL_P2P_DISABLE="1"
export NCCL_IB_DISABLE="1"

# Function to display help message
show_help() {
    echo
    echo "Usage: $0 [options]"
    echo
    echo "Description:"
    echo "  Script for model quantization and evaluation using vLLM"
    echo
    echo "Options:"
    echo "  -m, --model-dir DIR       Path to the source model directory containing the model files"
    echo "                            This directory should contain the model weights and configuration"
    echo "                            files in the standard HuggingFace format"
    echo "  -l, --max-model-len LEN   Maximum model length (required)"
    echo "  -q, --quantization TYPE   Quantization recipe type (default: fp8)"
    echo "                            Currently supported:"
    echo "                              - fp8: 8-bit floating point quantization"
    echo "                              - nvfp4: nvidia 4-bit floating point quantization"
    echo "  --dynamic  BOOL           Quantization dynamic configuration"
    echo "  --fp8kv    BOOL           Quantization use FP8KV cache schema"
    echo "  -d, --dry-run            Show commands without executing them"
    echo "  -h, --help               Show this help message"
    echo
    echo "Example:"
    echo "  CUDA_VISIBLE_DEVICES=0 $0 -m /path/to/model -l 8192"
    echo "  CUDA_VISIBLE_DEVICES=0,1 $0 -m /path/to/model -q fp8_kv -l 8192"
    echo "  CUDA_VISIBLE_DEVICES=0,1 $0 -m /path/to/model -q fp8_kv -l 8192 -d"
    exit 0
}

# Show help if no arguments provided
if [ $# -eq 0 ]; then
    show_help
fi

# Parse command line arguments
model_dir=""
quantization="fp8"
max_model_len=""
dry_run=false
dynamic=false
fp8kv=true

while [[ $# -gt 0 ]]; do
    case $1 in
    --model-dir|-m)
        if [ -z "$2" ] || [[ "$2" == --* ]]; then
            echo "Error: --model-dir/-m requires a value"
            show_help
        fi
        model_dir="$2"
        shift 2
        ;;
    --quantization|-q)
        if [ -z "$2" ] || [[ "$2" == --* ]]; then
            echo "Error: --quantization/-q requires a value"
            show_help
        fi
        quantization="$2"
        shift 2
        ;;
    --max-model-len|-l)
        if [ -z "$2" ] || [[ "$2" == --* ]]; then
            echo "Error: --max-model-len/-l requires a value"
            show_help
        fi
        max_model_len="$2"
        shift 2
        ;;
    --dynamic)
        dynamic=true
        shift
        ;;
    --fp8kv)
        fp8kv=true
        shift
        ;;
    --dry-run|-d)
        dry_run=true
        shift
        ;;
    --help|-h)
        show_help
        ;;
    *)
        echo "Error: Unknown option: $1"
        show_help
        ;;
    esac
done

# Check if model_dir directory exists
if [ ! -d "$model_dir" ]; then
    echo "Error: Model directory '$model_dir' does not exist"
    show_help
fi

# Validate max_model_len
if [ -z "$max_model_len" ]; then
    echo "Error: No max-model-len specified. Use --max-model-len to specify the maximum model length"
    show_help
fi

# Validate max_model_len is a number
if ! [[ "$max_model_len" =~ ^[0-9]+$ ]]; then
    echo "Error: max-model-len must be a positive integer"
    show_help
fi

# Get the number of GPUs from CUDA_VISIBLE_DEVICES
if [ -z "$CUDA_VISIBLE_DEVICES" ]; then
    echo "Error: CUDA_VISIBLE_DEVICES environment variable is not set"
    show_help
fi

gpu_count=$(echo $CUDA_VISIBLE_DEVICES | tr ',' '\n' | wc -l)
# Validate GPU count
if [ "$gpu_count" -lt 1 ]; then
    echo "Error: No GPUs specified in CUDA_VISIBLE_DEVICES"
    show_help
fi
# Set tp_size based on GPU count
tp_size=$gpu_count
echo "Using tensor parallel size: $tp_size (based on $gpu_count available GPUs)"

# Remove trailing slash if present
model_dir="${model_dir%/}"
# Get the base directory and name
model_base="${model_dir%/*}"
model_name="${model_dir##*/}"

dynamic_params=""
if [ "$dynamic" = true ]; then
    dynamic_params="--use-dynamic"
fi

fp8kv_params=""
if [ "$fp8kv" = true ]; then
    fp8kv_params="--use-fp8kv"
fi

# Function to execute or echo command based on dry-run mode
run_cmd() {
    if [ "$dry_run" = true ]; then
        echo "[DRY RUN] $*"
    else
        eval "$@"
        # Check the exit status of the last command
        if [ $? -ne 0 ]; then
            echo "Error: Command failed with exit code $?"
            echo "Failed command: $*"
            exit 1
        fi
    fi
}

# # Remove existing quantized model directory
# run_cmd "rm -rvf ${quantized_model_dir}"

# Run quantization
run_cmd "python3 vllm_quantization_kv_args.py --model-dir ${model_dir} --quantization ${quantization} --max-model-len ${max_model_len} --clean-output-dir ${dynamic_params} ${fp8kv_params}"


# model_path="${model_dir}/pytorch_model"
# run_cmd "lm_eval --model vllm --model_args pretrained=${model_dir}/pytorch_model,add_bos_token=True,gpu_memory_utilization=0.8,tensor_parallel_size=${tp_size} \
#     --batch_size auto --max_batch_size 8 --limit 200 \
#     --task gsm8k --num_fewshot=5"

# model_path="${model_dir}/pytorch_model${suffix}"
# run_cmd "lm_eval --model vllm --model_args pretrained=${model_dir}/pytorch_model${suffix},add_bos_token=True,gpu_memory_utilization=0.8,tensor_parallel_size=${tp_size} \
#     --batch_size auto --max_batch_size 8 --limit 200 \
#     --task gsm8k --num_fewshot=5"

    # --tasks leaderboard_bbh,leaderboard_gpqa,leaderboard_ifeval,leaderboard_math_hard,leaderboard_mmlu_pro,leaderboard_musr
    # --tasks leaderboard_mmlu_pro

# HF_ENDPOINT=https://hf-mirror.com NCCL_P2P_DISABLE="1" NCCL_IB_DISABLE="1" CUDA_VISIBLE_DEVICES=2 lm_eval --model vllm --model_args pretrained=$MODEL,add_bos_token=True,gpu_memory_utilization=0.8,kv_cache_dtype=fp8,trust_remote_code=True --tasks hellaswag  --batch_size auto

# HF_ENDPOINT=https://hf-mirror.com NCCL_P2P_DISABLE="1" NCCL_IB_DISABLE="1" CUDA_VISIBLE_DEVICES=2 lm_eval \
#     --model vllm \
#     --model_args pretrained=$MODEL,add_bos_token=True,gpu_memory_utilization=0.8,kv_cache_dtype=fp8,trust_remote_code=True \
#     --tasks mmlu --num_fewshot 0 --batch_size auto --max_batch_size 8 --limit 100
#     # --tasks gsm8k,mmlu,glue,cmmlu --num_fewshot 0 --batch_size auto --max_batch_size 8 --limit 100
