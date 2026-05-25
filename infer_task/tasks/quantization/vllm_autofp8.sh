#!/bin/bash

set -e

# Default values
# export CUDA_VISIBLE_DEVICES=4
export HF_ENDPOINT=https://hf-mirror.com
export NCCL_P2P_DISABLE="1"
export NCCL_IB_DISABLE="1"

QUANTIZATION="fp8_full"
DRY_RUN=false

# Help function
show_help() {
    echo "Usage: $0 [options]"
    echo
    echo "Description:"
    echo "  Script for quantizing LLM models using vLLM with automatic FP8 quantization"
    echo
    echo "Options:"
    echo "  -m, --model-dir DIR       Path to the source model directory containing the model files"
    echo "                            This directory should contain the model weights and configuration"
    echo "                            files in the standard HuggingFace format"
    echo
    echo "  -q, --quantization TYPE   Specifies the quantization method to apply"
    echo "                            Currently supported:"
    echo "                              - fp8_full: 8-bit floating point quantization (default)"
    echo "                            The quantized model will be saved in a new directory"
    echo "                            with '_fp8_full' suffix"
    echo
    echo "  --dry-run                 Preview the commands that would be executed without"
    echo "                            actually running them"
    echo
    echo "  -h, --help                Display this help message and exit"
    echo
    echo "Examples:"
    echo "  CUDA_VISIBLE_DEVICES=0 $0 -m /path/to/model/dir              # Quantize model using default fp8 method"
    echo "  CUDA_VISIBLE_DEVICES=0,1 $0 -m /path/to/model/dir -q fp8       # Explicitly specify fp8 quantization"
    echo "  CUDA_VISIBLE_DEVICES=0,1 $0 -m /path/to/model/dir --dry-run    # Preview the quantization process"
    exit 1
}

# Parse command line arguments
while [ "$#" -gt 0 ]; do
    case "$1" in
        -m|--model-dir)
            model_dir="$2"
            shift 2
            ;;
        -q|--quantization)
            QUANTIZATION="$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=true
            shift
            ;;
        -h|--help)
            show_help
            ;;
        *)
            echo "Unknown option: $1"
            show_help
            ;;
    esac
done

# Check required parameters
if [ -z "$model_dir" ]; then
    echo "Error: --model-dir is required"
    show_help
fi

# Validate quantization parameter
if [ "$QUANTIZATION" != "fp8_full" ]; then
    echo "Error: Currently only 'fp8' quantization is supported"
    exit 1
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
quantized_model_name=""

# Set quantized model directory based on quantization type
case "$QUANTIZATION" in
    "fp8_full")
        quantized_model_name="${model_name}_fp8_full"
        extra_model_dir="${model_base}/${model_name}_fp8_w8a8"
        quantized_model_dir="${model_base}/${quantized_model_name}"
        ;;
    *)
        echo "Error: Unsupported quantization type"
        exit 1
        ;;
esac

if [ -z "$quantized_model_name" ]; then
    echo "Error: Unsupported quantization type"
    exit 1
fi

# Function to execute or echo command based on dry-run mode
run_cmd() {
    if [ "$DRY_RUN" = true ]; then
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

run_cmd "rm -rvf ${quantized_model_dir}"
run_cmd "rm -rvf ${extra_model_dir}"

cd /home/homework/tasks/quantization
run_cmd python3 vllm_autofp8_args.py --model-dir "${model_dir}" --output-dir "${quantized_model_dir}" --clean-output-dir

# Generate md5sums for both directories
run_cmd "cd ${model_base}"
run_cmd "find ${model_name} ${quantized_model_name} -type f | sort | xargs md5sum > md5sums.txt"


# lm_eval --model vllm --model_args pretrained=${model_dir}/pytorch_model,add_bos_token=True,gpu_memory_utilization=0.5,tensor_parallel_size=2 \
#     --batch_size auto --max_batch_size 8 --limit 200 \
#     --task gsm8k --num_fewshot=5

# lm_eval --model vllm --model_args pretrained=${model_dir}/pytorch_model${suffix},add_bos_token=True,gpu_memory_utilization=0.5,tensor_parallel_size=2 \
#     --batch_size auto --max_batch_size 8 --limit 200 \
#     --task gsm8k --num_fewshot=5
