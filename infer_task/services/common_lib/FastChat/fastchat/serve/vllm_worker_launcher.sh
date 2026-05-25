#!/bin/bash

set -e

# for local testing
if [ "${DEV_MODE}" = "1" ]; then
    echo "DEV_MODE: ${DEV_MODE} is set, sleep infinity"
    /bin/sh -c "while sleep infinity; do :; done"
    exit
fi

# always disable usage stats - vllm, lmcache
export LMCACHE_TRACK_USAGE=false
export VLLM_NO_USAGE_STATS=1
echo "LMCACHE_TRACK_USAGE: ${LMCACHE_TRACK_USAGE}, VLLM_NO_USAGE_STATS: ${VLLM_NO_USAGE_STATS} in vllm_worker_launcher.sh"

# 检查 vllm 版本
vllm_version=$(pip show vllm | grep Version | awk '{print $2}')

# 判断 vllm 版本是否 > 0.8，只有 0.8 以上版本才支持启用 v1 引擎
vllm_support_v1=0
if [ "$(echo -e "${vllm_version}\n0.8.0" | sort -V | head -n1)" == "0.8.0" ]; then
    vllm_support_v1=1
fi
echo "vllm version: ${vllm_version}, vllm support v1: ${vllm_support_v1}"

# Constants
declare -r VALID_ATTENTION_BACKENDS=("FLASH_ATTN" "XFORMERS" "FLASHINFER" "TRITON_ATTN_VLLM_V1" "TRITON_ATTN")
declare -r DEFAULT_MODEL_DIR="/home/homework/model_weights"
declare -r DEFAULT_PORT=8080
declare -r DEFAULT_HOST="0.0.0.0"
declare -r VALID_VLLM_TASKS=("auto" "classify" "draft" "embed" "embedding" "generate" "reward" "score" "transcription")
declare -r DEFAULT_VLLM_TASK="auto"
declare -r DEFAULT_MAX_MODEL_LEN=4096
declare -r DEFAULT_TP_SIZE=1
declare -r DEFAULT_DP_SIZE=1
declare -r DEFAULT_BLOCK_SIZE=16
declare -r DEFAULT_VLLM_ATTENTION_BACKEND=""
declare -r DEFAULT_MAX_NUM_SEQS=256
declare -r DEFAULT_GPU_MEMORY_UTILIZATION=0.85
declare -r DEFAULT_MULTI_TOKEN_STEPS=5
declare -r DEFAULT_MAX_LORA_RANK=64
declare -r DEFAULT_MAX_LORAS=5
declare -r DEFAULT_KV_CACHE_DTYPE="auto"
declare -r DEFAULT_GENERATION_CONFIG=""
declare -r DEFAULT_DISABLE_SLIDING_WINDOW=1
declare -r DEFAULT_ENABLE_MULTIMODAL_ENCODER_DATA_PARALLEL=0
declare -r DEFAULT_LIMIT_MM_PER_PROMPT=""
declare -r DEFAULT_ENABLE_LOG_REQUESTS=0

# Function to print usage information
print_usage() {
    echo "Usage: $0 [options]"
    echo "Options:"
    echo "  --dry-run                           Enable dry run mode"
    echo "  --host HOST                         Inference service host (default: 0.0.0.0)"
    echo "  --port PORT                         Inference service port (default: 8080)"
    echo "  --model-name NAME                   Model name"
    echo "  --vllm-task NAME                    Task name, (default:auto, Optional: auto,classify,draft,embed,embedding,generate,reward,score,transcription)"
    echo "  --model-dir DIR                     Model weights directory (default: /home/homework/model_weights)"
    echo "  --max-model-len LEN                 Maximum model context length (default: 4096)"
    echo "  --tp-size NUM                       Tensor parallel size (default: 1)"
    echo "  --dp-size NUM                       Data parallel size (default: 1)"
    echo "  --block-size NUM                    Block size (default: 16)"
    echo "  --gpu-memory-utilization NUM        GPU memory utilization (default: 0.85)"
    echo "  --max-num-seqs NUM                  Maximum parallel sequences (default: 256)"
    echo "  --attention-backend BACKEND         VLLM attention backend (FLASH_ATTN|XFORMERS|FLASHINFER|TRITON_ATTN_VLLM_V1|TRITON_ATTN)"
    echo "  --enable-vllm-v1 NUM                Enable VLLM v1 engine (0|1)"
    echo "  --enable-apc NUM                    Enable APC (0|1)"
    echo "  --enable-cp NUM                     Enable CP (0|1)"
    echo "  --enable-lora NUM                   Enable lora (0|1)"
    echo "  --tool-call-parser PARSER           Tool call parser type (hermes|deepseek_r1|qwen3|custom_qwen3)"
    echo "  --max-num-batched-tokens NUM        Maximum number of batched tokens"
    echo "  --multi-token-steps NUM             Number of tokens per chunk"
    echo "  --max-loras NUM                     Maximum lora amount"
    echo "  --max-lora-rank NUM                 Maximun lora rank"
    echo "  --adapter-names NAME                Lora adpater names, use ',' segment"
    echo "  --lora-paths PATH                   Lora mode dir, use ',' segment"
    echo "  --quantization TYPE                 Quantization type"
    echo "  --kv-cache-dtype TYPE               KV cache data type (auto|fp8|fp16|bf16)"
    echo "  --logging-format-json NUM           Enable JSON logging format (0|1)"
    echo "  --lmcache-config-path PATH          LMCache configuration file path"
    echo "  --enable-reasoning NUM              Enable model with reasoning mode (0|1)"
    echo "  --reasoning-parser TYPE             use reasoning parser to split reasoning content, (deepseek_r1,qwen3, custom_qwen3)"
    echo "  --enable-control-vector NUM         Enable control vector adapter(0|1)"
    echo "  --max-control-vectors NUM           Maxium control vector amount"
    echo "  --control-vector-config-path PATH   Control vector config path, json format"
    echo "  --trust-remote-code NUM             Enable trust remote code (0|1)"
    echo "  --enable-multimodal-encoder-data-parallel NUM   Enable multimodal encoder data parallel (0|1)"
    echo "  --limit-mm-per-prompt               Defaults to 1 (V0) or 999 (V1) for each modality. For example,  16 images and 2 videos per prompt: {"images": 16, "videos": 2}"
    echo "  --disable-sliding-window NUM        Disable sliding window (0|1)"
    echo "  --generation-config CONFIG          Generation configuration (default)"
    echo "  --enable-log-requests NUM           Enable log requests (0|1)"
    echo "  --show-hidden-metrics-for-version VERSION  Show deprecated/hidden metrics (e.g., 0.10 for vllm 0.11.x)"
    echo "  --help                              Show this help message"
}

# Function to parse command line arguments
parse_args() {
    # Check if no arguments provided
    if [ $# -eq 0 ]; then
        print_usage
        exit 1
    fi

    while [[ $# -gt 0 ]]; do
        case $1 in
            --help)
                print_usage
                exit 0
                ;;
            --dry-run)
                dry_run=1
                shift
                ;;
            --host)
                host="$2"
                shift 2
                ;;
            --port)
                port="$2"
                shift 2
                ;;
            --model-name)
                model_name="$2"
                shift 2
                ;;
            --vllm-task)
                vllm_task="$2"
                shift 2
                ;;
            --model-dir)
                model_dir="$2"
                shift 2
                ;;
            --max-model-len)
                max_model_len="$2"
                shift 2
                ;;
            --tp-size)
                tp_size="$2"
                shift 2
                ;;
            --dp-size)
                dp_size="$2"
                shift 2
                ;;
            --max-num-seqs)
                max_num_seqs="$2"
                shift 2
                ;;
            --block-size)
                block_size="$2"
                shift 2
                ;;
            --gpu-memory-utilization)
                gpu_memory_utilization="$2"
                shift 2
                ;;
            --attention-backend)
                vllm_attention_backend="$2"
                shift 2
                ;;
            --enable-vllm-v1)
                enable_vllm_v1="$2"
                shift 2
                ;;
            --enable-apc)
                enable_apc="$2"
                shift 2
                ;;
            --enable-cp)
                enable_cp="$2"
                shift 2
                ;;
            --enable-lora)
                enable_lora="$2"
                shift 2
                ;;
            --tool-call-parser)
                tool_call_parser="$2"
                shift 2
                ;;
            --max-num-batched-tokens)
                max_num_batched_tokens="$2"
                shift 2
                ;;
            --multi-token-steps)
                multi_token_steps="$2"
                shift 2
                ;;
            --quantization)
                quantization="$2"
                shift 2
                ;;
            --kv-cache-dtype)
                kv_cache_dtype="$2"
                shift 2
                ;;
            --max-loras)
                max_loras="$2"
                shift 2
                ;;
            --max-lora-rank)
                max_lora_rank="$2"
                shift 2
                ;;
            --lora-paths)
                lora_paths="$2"
                shift 2
                ;;
            --adapter-names)
                adapter_names="$2"
                shift 2
                ;;
            --logging-format-json)
                logging_format_json="$2"
                shift 2
                ;;
            --lmcache-config-path)
                lmcache_config_path="$2"
                shift 2
                ;;
            --enable-reasoning)
                enable_reasoning="$2"
                shift 2
                ;;
            --reasoning-parser)
                reasoning_parser="$2"
                shift 2
                ;;
            --enable-control-vector)
                enable_control_vector="$2"
                shift 2
                ;;
            --max-control-vectors)
                max_control_vectors="$2"
                shift 2
                ;;
            --control-vector-config-path)
                control_vector_config_path="$2"
                shift 2
                ;;
            --trust-remote-code)
                trust_remote_code="$2"
                shift 2
                ;;
            --generation-config)
                generation_config="$2"
                shift 2
                ;;
            --enable-multimodal-encoder-data-parallel)
                enable_multimodal_encoder_data_parallel="$2"
                shift 2
                ;;
            --limit-mm-per-prompt)
                limit_mm_per_prompt="$2"
                shift 2
                ;;
            --disable-sliding-window)
                disable_sliding_window="$2"
                shift 2
                ;;
            --enable-log-requests)
                enable_log_requests="$2"
                shift 2
                ;;
            --show-hidden-metrics-for-version)
                show_hidden_metrics_for_version="$2"
                shift 2
                ;;
            *)
                echo "Error: Unknown parameter: $1"
                print_usage
                exit 1
                ;;
        esac
    done
}
# Function to set default values
set_defaults() {
    host=${host:-${INFER_HOST:-$DEFAULT_HOST}}
    port=${port:-${INFER_PORT:-$DEFAULT_PORT}}
    model_name=${model_name:-${INFER_MODEL_ID:-unknown}}
    vllm_task=${vllm_task:-${INFER_VLLM_TASK:-$DEFAULT_VLLM_TASK}}
    model_dir=${model_dir:-${INFER_MODEL_DIR:-$DEFAULT_MODEL_DIR}}
    max_model_len=${max_model_len:-${INFER_MODEL_MAX_LEN:-$DEFAULT_MAX_MODEL_LEN}}
    tp_size=${tp_size:-${INFER_TP_SIZE:-$DEFAULT_TP_SIZE}}
    dp_size=${dp_size:-${INFER_DP_SIZE:-$DEFAULT_DP_SIZE}}
    max_num_seqs=${max_num_seqs:-${INFER_MAX_NUM_SEQS:-$DEFAULT_MAX_NUM_SEQS}}
    block_size=${block_size:-${INFER_BLOCK_SIZE:-$DEFAULT_BLOCK_SIZE}}
    gpu_memory_utilization=${gpu_memory_utilization:-${INFER_GPU_MEMORY_UTILIZATION:-$DEFAULT_GPU_MEMORY_UTILIZATION}}
    vllm_attention_backend=${vllm_attention_backend:-${INFER_VLLM_ATTENTION_BACKEND:-$DEFAULT_VLLM_ATTENTION_BACKEND}}
    enable_vllm_v1=${enable_vllm_v1:-${INFER_ENABLE_VLLM_V1:-1}}
    enable_apc=${enable_apc:-${INFER_ENABLE_APC:-0}}
    enable_cp=${enable_cp:-${INFER_ENABLE_CP:-0}}
    enable_lora=${enable_lora:-${INFER_ENABLE_LORA:-0}}
    tool_call_parser=${tool_call_parser:-${INFER_TOOL_CALL_PARSER:-}}
    max_num_batched_tokens=${max_num_batched_tokens:-${INFER_CP_MAX_NUM_BATCHED_TOKENS:-0}}
    max_lora_rank=${max_lora_rank:-${INFER_LORA_MAX_LORA_RANK:-$DEFAULT_MAX_LORA_RANK}}
    max_loras=${max_loras:-${INFER_LORA_MAX_LORAS:-$DEFAULT_MAX_LORAS}}
    adapter_names=${adapter_names:-${INFER_LORA_ADAPTER_NAMES:-}}
    lora_paths=${lora_paths:-${INFER_LORA_PATHS:-}}
    multi_token_steps=${multi_token_steps:-${INFER_MULTI_TOKEN_STEPS:-$DEFAULT_MULTI_TOKEN_STEPS}}
    quantization=${quantization:-${INFER_QUANTIZATION:-}}
    kv_cache_dtype=${kv_cache_dtype:-${INFER_KV_CACHE_DTYPE:-$DEFAULT_KV_CACHE_DTYPE}}
    logging_format_json=${logging_format_json:-${INFER_LOGGING_FORMAT_JSON:-1}}
    lmcache_config_path=${lmcache_config_path:-${INFER_LMCACHE_CONFIG_PATH:-}}
    enable_reasoning=${enable_reasoning:-${INFER_ENABLE_REASONING:-0}}
    reasoning_parser=${reasoning_parser:-${INFER_REASONING_PARSER:-}}
    enable_control_vector=${enable_control_vector:-${INFER_ENABLE_CONTROL_VECTOR:-0}}
    max_control_vectors=${max_control_vectors:-${INFER_MAX_CONTROL_VECTOR_NUM:-0}}
    control_vector_config_path=${control_vector_config_path:-${INFER_CONTROL_VECTOR_CONFIG_PATH:-}}
    generation_config=${generation_config:-${INFER_GENERATION_CONFIG:-$DEFAULT_GENERATION_CONFIG}}
    trust_remote_code=${trust_remote_code:-${INFER_TRUST_REMOTE_CODE:-0}}
    enable_multimodal_encoder_data_parallel=${enable_multimodal_encoder_data_parallel:-${INFER_ENABLE_MULTIMODAL_ENCODER_DATA_PARALLEL:-$DEFAULT_ENABLE_MULTIMODAL_ENCODER_DATA_PARALLEL}}
    limit_mm_per_prompt=${limit_mm_per_prompt:-${INFER_LIMIT_MM_PER_PROMPT:-$DEFAULT_LIMIT_MM_PER_PROMPT}}
    disable_sliding_window=${disable_sliding_window:-${INFER_DISABLE_SLIDING_WINDOW:-$DEFAULT_DISABLE_SLIDING_WINDOW}}
    enable_log_requests=${enable_log_requests:-${INFER_ENABLE_LOG_REQUESTS:-$DEFAULT_ENABLE_LOG_REQUESTS}}
    show_hidden_metrics_for_version=${show_hidden_metrics_for_version:-${INFER_SHOW_HIDDEN_METRICS_FOR_VERSION:-}}
    vllm_tuned_config_folder=${vllm_tuned_config_folder:-${INFER_VLLM_TUNED_CONFIG_FOLDER:-}}
}

# deprecated params
validate_deprecated_params() {
    if [ -n "${INFER_MODEL_MAX_NUM_SEQS}" ]; then
        echo "Error: INFER_MODEL_MAX_NUM_SEQS is deprecated, please use INFER_MAX_NUM_SEQS instead"
        exit 1
    fi

    if [ -n "${INFER_LM_CACHE_CONFIG_PATH}" ]; then
        echo "Error: INFER_LM_CACHE_CONFIG_PATH is deprecated, please use INFER_LMCACHE_CONFIG_PATH instead"
        exit 1
    fi
}

# Function to validate INFER_VLLM_TUNED_CONFIG_FOLDER
validate_vllm_tuned_config_folder() {
    if [ -n "${vllm_tuned_config_folder}" ]; then
        # Check if the directory exists
        if [ ! -d "${vllm_tuned_config_folder}" ]; then
            echo "Error: INFER_VLLM_TUNED_CONFIG_FOLDER directory not found: ${vllm_tuned_config_folder}"
            exit 1
        fi

        # Check if there are any files matching the pattern: E=<number>,N=<number>,device_name=<name>,dtype=<type>.json
        # Pattern: E=数字,N=数字,device_name=设备名,dtype=类型.json
        found_config=0
        for file in "${vllm_tuned_config_folder}"/*; do
            if [ -f "${file}" ]; then
                filename=$(basename "${file}")
                # Use regex to match the pattern: E=<number>,N=<number>,device_name=<name>,dtype=<type>.json
                if [[ "${filename}" =~ ^E=[0-9]+,N=[0-9]+,device_name=[^,]+,dtype=[^,]+\.json$ ]]; then
                    found_config=1
                    echo "Found tuned config file: ${filename}"
                    break
                fi
            fi
        done

        if [ ${found_config} -eq 0 ]; then
            echo "Error: No valid tuned config file found in INFER_VLLM_TUNED_CONFIG_FOLDER: ${vllm_tuned_config_folder}"
            echo "       Expected file pattern: E=<number>,N=<number>,device_name=<name>,dtype=<type>.json"
            echo "       Example: E=128,N=768,device_name=NVIDIA_GeForce_RTX_4090,dtype=fp8_w8a8.json"
            exit 1
        fi
    fi
}

# Function to validate parameters
validate_params() {
    validate_deprecated_params

    # Validate INFER_VLLM_TUNED_CONFIG_FOLDER if set
    validate_vllm_tuned_config_folder

    # Validate port
    if ! [[ "${port}" =~ ^[0-9]+$ ]] || [ "${port}" -lt 1 ] || [ "${port}" -gt 65535 ]; then
        echo "Error: Invalid port number: ${port}"
        exit 1
    fi

    # Validate max_model_len
    if ! [[ "${max_model_len}" =~ ^[0-9]+$ ]] || [ "${max_model_len}" -lt 1 ]; then
        echo "Error: Invalid max_model_len: ${max_model_len}"
        exit 1
    fi

    # Validate tp_size
    if ! [[ "${tp_size}" =~ ^[0-9]+$ ]] || [ "${tp_size}" -lt 1 ]; then
        echo "Error: Invalid tp-size: ${tp_size}"
        exit 1
    fi

    # Validate dp_size
    if ! [[ "${dp_size}" =~ ^[0-9]+$ ]] || [ "${dp_size}" -lt 1 ]; then
        echo "Error: Invalid dp-size: ${dp_size}"
        exit 1
    fi

    # Validate max_num_seqs
    if ! [[ "${max_num_seqs}" =~ ^[0-9]+$ ]] || [ "${max_num_seqs}" -lt 1 ]; then
        echo "Error: Invalid max_num_seqs: ${max_num_seqs}"
        exit 1
    fi

    # Validate gpu_memory_utilization
    if ! [[ "${gpu_memory_utilization}" =~ ^[0-9]+(\.[0-9]+)?$ ]] || [ $(awk -v n="${gpu_memory_utilization}" 'BEGIN {print (n > 1)}') -eq 1 ]; then
        echo "Error: Invalid gpu_memory_utilization: ${gpu_memory_utilization}"
        exit 1
    fi

    # Validate show_hidden_metrics_for_version
    # vLLM 源码中只做字符串比较: version_str == f"{0}.{minor - 1}"
    # 格式必须是 0.xx (如 0.10, 0.11)，且必须等于当前 vllm 次版本号 - 1
    if [ -n "${show_hidden_metrics_for_version}" ]; then
        # 格式校验
        if ! [[ "${show_hidden_metrics_for_version}" =~ ^0\.[0-9]+$ ]]; then
            echo "Error: Invalid show_hidden_metrics_for_version format: ${show_hidden_metrics_for_version}"
            echo "       Format must be 0.xx (e.g., 0.10 for vllm 0.11.x, 0.11 for vllm 0.12.x)"
            exit 1
        fi
        # 校验是否等于当前 vllm 次版本号 - 1
        # 例如 vllm 0.11.x 必须传 0.10
        vllm_minor=$(echo "${vllm_version}" | cut -d. -f2)
        expected_version="0.$((vllm_minor - 1))"
        if [ "${show_hidden_metrics_for_version}" != "${expected_version}" ]; then
            echo "Error: show_hidden_metrics_for_version must be ${expected_version} for vllm ${vllm_version}"
            echo "       Got: ${show_hidden_metrics_for_version}"
            exit 1
        fi
    fi

    # Validate attention backend
    local valid_backend=0
    for backend in "${VALID_ATTENTION_BACKENDS[@]}"; do
        if [ "${vllm_attention_backend}" = "$backend" ]; then
            valid_backend=1
            break
        fi
    done

    if [ "${vllm_attention_backend}" = "" ]; then
        # 当前 vllm v1 attention backend 代码不完善，某些特殊case需要使用默认attention backend，比如 Qwen2.5-VL 模型
        echo "Warning: No attention backend specified, using default attention backend. "
        valid_backend=1
    fi

    if [ $valid_backend -eq 0 ]; then
        echo "Error: Invalid attention backend: ${vllm_attention_backend}"
        exit 1
    fi

    # Validate task
    local valid_task=0
    for valid_task in "${VALID_VLLM_TASKS[@]}"; do
        if [ "${vllm_task}" = "$valid_task" ]; then
            valid_task=1
            break
        fi
    done

    if [ "${vllm_task}" = "" ]; then
        valid_task=1
    fi

    if [ $valid_task -eq 0 ]; then
        echo "Error: Invalid Task: ${vllm_task}"
        exit 1
    fi

    # Validate boolean flags
    for param in "enable_vllm_v1" "enable_apc" "enable_cp" "enable_lora" "enable_reasoning" "enable_control_vector" "logging_format_json"; do
        if ! [[ "${!param}" =~ ^[01]$ ]]; then
            echo "Error: Invalid $param: ${!param}"
            exit 1
        fi
    done

    # Validate max_num_batched_tokens
    if ! [[ "${max_num_batched_tokens}" =~ ^[0-9]+$ ]]; then
        echo "Error: Invalid max_num_batched_tokens: ${max_num_batched_tokens}"
        exit 1
    fi

    # Validate multi_token_steps
    if ! [[ "${multi_token_steps}" =~ ^[0-9]+$ ]] || [ "${multi_token_steps}" -lt 1 ]; then
        echo "Error: Invalid multi_token_steps: ${multi_token_steps}"
        exit 1
    fi

}

# Function to print effective parameters
print_effective_params() {
    echo "Effective parameters: " \
        "dry_run=${dry_run} " \
        "host=${host} " \
        "port=${port} " \
        "model_name=${model_name} " \
        "model_dir=${model_dir} " \
        "max_model_len=${max_model_len} " \
        "tp_size=${tp_size} " \
        "dp_size=${dp_size} " \
        "max_num_seqs=${max_num_seqs} " \
        "disable_sliding_window=${disable_sliding_window} " \
        "gpu_memory_utilization=${gpu_memory_utilization} " \
        "vllm_attention_backend=${vllm_attention_backend} " \
        "enable_vllm_v1=${enable_vllm_v1} " \
        "enable_apc=${enable_apc} " \
        "enable_cp=${enable_cp} " \
        "enable_lora=${enable_lora} " \
        "tool_call_parser=${tool_call_parser} " \
        "max_num_batched_tokens=${max_num_batched_tokens} " \
        "max_loras=${max_loras}" \
        "max_lora_rank=${max_lora_rank}" \
        "adapter_names=${adapter_names}" \
        "lora_paths=${lora_paths}" \
        "multi_token_steps=${multi_token_steps} " \
        "quantization=${quantization} " \
        "kv_cache_dtype=${kv_cache_dtype} " \
        "logging_format_json=${logging_format_json} " \
        "lmcache_config_path=${lmcache_config_path}" \
        "enable_reasoning=${enable_reasoning}" \
        "reasoning_parser=${reasoning_parser}" \
        "generation_config=${generation_config}" \
        "enable_multimodal_encoder_data_parallel=${enable_multimodal_encoder_data_parallel}" \
        "limit_mm_per_prompt=${limit_mm_per_prompt}" \
        "trust_remote_code=${trust_remote_code}"
}

# Function to validate model directory
validate_model_dir() {
    if [ ! -d "${model_dir}" ] || [ ! -f "${model_dir}/config.json" ]; then
        echo "Error: model_dir not found: ${model_dir}"
        exit 1
    fi
}

cd /home/homework

# Parse command line arguments
parse_args "$@"

# Set default values
set_defaults

# Validate parameters
validate_params

# Validate model directory
validate_model_dir

# Print effective parameters
print_effective_params

# TODO: 验证 vllm 安装

# export CUDA_VISIBLE_DEVICES=4

# 验证日志 json 格式
if [ "${logging_format_json}" = "1" ]; then
    env_params="ZLOG_LOGGING_FORMAT_JSON=1" # 开启 zlog 日志 json 格式
else
    env_params="ZLOG_LOGGING_FORMAT_JSON=0" # 关闭 zlog 日志 json 格式
fi

# PROMETHEUS 支持多进程采集
# See https://prometheus.github.io/client_python/multiprocess/
# prometheus_dir=
prometheus_dir=${WORKER_PROMETHEUS_DIR:-/tmp/prometheus_data}
if [ -n "${prometheus_dir}" ]; then
    if [ -d "${prometheus_dir}" ]; then
        rm -rf ${prometheus_dir}
    fi
    mkdir -p ${prometheus_dir}
    env_params="${env_params} PROMETHEUS_MULTIPROC_DIR=${prometheus_dir}"
fi

# 指定 vllm 日志输入为 json 格式
# see https://docs.vllm.ai/en/latest/getting_started/examples/logging_configuration.html
# vllm_logging_config=
vllm_logging_config=${WORKER_VLLM_LOGGING_CONFIG:-/home/homework/FastChat/fastchat/serve/vllm_logging_config.json}
if [ -n "${vllm_logging_config}" ] && [ -f "${vllm_logging_config}" ]; then
    env_params="${env_params} VLLM_CONFIGURE_LOGGING=1 VLLM_LOGGING_CONFIG_PATH=${vllm_logging_config}"
fi

# bug fixing
env_params="${env_params} VLLM_ENGINE_ITERATION_TIMEOUT_S=90" # see https://github.com/vllm-project/vllm/issues/5060#issuecomment-2335142065

# INFER_VLLM_TUNED_CONFIG_FOLDER: 传递 tuned config 文件夹路径给 vllm worker
if [ -n "${vllm_tuned_config_folder}" ]; then
    env_params="${env_params} VLLM_TUNED_CONFIG_FOLDER=${vllm_tuned_config_folder}"
fi

# vllm 推理后端选择
if [ "${vllm_attention_backend}" = "XFORMERS" ]; then
    env_params="${env_params} VLLM_ATTENTION_BACKEND=XFORMERS"
elif [ "${vllm_attention_backend}" = "TRITON_ATTN_VLLM_V1" ] || [ "${vllm_attention_backend}" = "TRITON_ATTN" ]; then
    # if vllm version >= 0.11.0, use TRITON_ATTN
    if [ "$(echo -e "${vllm_version}\n0.11.0" | sort -V | head -n1)" == "0.11.0" ]; then
        env_params="${env_params} VLLM_ATTENTION_BACKEND=TRITON_ATTN"
    else
        env_params="${env_params} VLLM_ATTENTION_BACKEND=TRITON_ATTN_VLLM_V1"
    fi
    if [ "${enable_vllm_v1}" != "1" ]; then
        echo "Error: TRITON_ATTN_VLLM_V1 only support vllm v1, please set enable_vllm_v1=1"
        exit 1
    fi
elif [ "${vllm_attention_backend}" = "FLASHINFER" ]; then
    env_params="${env_params} VLLM_ATTENTION_BACKEND=FLASHINFER VLLM_FLASHINFER_FORCE_TENSOR_CORES=1"
elif [ "${vllm_attention_backend}" = "FLASH_ATTN" ]; then
    env_params="${env_params} VLLM_ATTENTION_BACKEND=FLASH_ATTN"
    # export VLLM_FLASH_ATTN_VERSION=3 # see: src_vllm/vllm/vllm_flash_attn/fa_utils.py:_is_fa3_supported()
fi

lora_params=""
if [ "${enable_lora}" = "1" ]; then
    # Validate max_lora_rank and max_loras is a valid positive integer
    if ! [[ "${max_lora_rank}" =~ ^[0-9]+$ ]]; then
        echo "Error: max_lora_rank must be a positive integer, got: ${max_lora_rank}"
        exit 1
    fi
    if ! [[ "${max_loras}" =~ ^[0-9]+$ ]]; then
        echo "Error: max_loras must be a positive integer, got: ${max_loras}"
        exit 1
    fi
    if [ "${lora_paths}" == "" ] || [ "${adapter_names}" == "" ]; then
        echo "Error: lora_paths or adapter_names must be a defined value, lora_paths: ${lora_paths}, adapters_names: ${adapters_names}"
        exit 1
    fi
    if [ "${max_loras}" -gt 0 ] && [ "${max_lora_rank}" -gt 0 ] ; then
        lora_params="--enable-lora --max-loras ${max_loras} --max-lora-rank ${max_lora_rank} --adapter-names ${adapter_names} --lora-paths ${lora_paths}"
    fi
fi

#enable-auto-tool-choice
#tool-call-parser
tool_params=""
if [ "${tool_call_parser}" != "" ]; then
   tool_params="--enable-auto-tool-choice --tool-call-parser ${tool_call_parser}"
fi

trust_remote_code_params=""
if [ "${trust_remote_code}" = "1" ]; then
    trust_remote_code_params="--trust-remote-code"
fi

# vllm engine 版本选择
if [ "${enable_vllm_v1}" = "1" ]; then
    if [ "${vllm_support_v1}" = "0" ]; then
        echo "Error: vllm version must be >= 0.8.0, got: ${vllm_version}, please upgrade vllm to higher version"
        exit 1
    fi
    env_params="${env_params} VLLM_USE_V1=1 VLLM_ENABLE_V1_MULTIPROCESSING=1 VLLM_WORKER_MULTIPROC_METHOD=spawn" # v0.8.5-post1 以上推荐使用 v1
else
    env_params="${env_params} VLLM_USE_V1=0"
fi

# Build chunked prefill parameters
chunked_prefill_params=""
if [ "${enable_cp}" = "1" ]; then
    chunked_prefill_params="--enable-chunked-prefill"
    # Validate max_num_batched_tokens is a valid positive integer
    if ! [[ "${max_num_batched_tokens}" =~ ^[0-9]+$ ]]; then
        echo "Error: max_num_batched_tokens must be a positive integer, got: ${max_num_batched_tokens}"
        exit 1
    fi
    if [ "${max_num_batched_tokens}" -gt 0 ]; then
        chunked_prefill_params="${chunked_prefill_params} --max-num-batched-tokens ${max_num_batched_tokens}"
    fi
else
    if [ "${vllm_support_v1}" = "1" ]; then
        # 新版本 vllm 才支持该参数
        chunked_prefill_params="--no-enable-chunked-prefill"
    fi
fi

# Build APC parameters
apc_params=""
if [ "${enable_apc}" = "1" ]; then
    apc_params="--enable-prefix-caching"
else
    if [ "${vllm_support_v1}" = "1" ]; then
        # 新版本 vllm 才支持该参数
        apc_params="--no-enable-prefix-caching"
    fi
fi

# build LMCACHE params
lmcache_params=""
if [ -n "${lmcache_config_path}" ]; then
    if [ ! -f "${lmcache_config_path}" ]; then
        echo "Error: lmcache_config_path not found: ${lmcache_config_path}"
        exit 1
    fi

    if [ "${enable_vllm_v1}" = "1" ]; then
        env_params="${env_params} LMCACHE_CONFIG_FILE=${lmcache_config_path} LMCACHE_USE_EXPERIMENTAL=True"
        lmcache_params="--kv-transfer-config '{\"kv_connector\":\"LMCacheConnectorV1\", \"kv_role\":\"kv_both\"}'"

        # 验证 lmcache 包, 如果导入失败, 则退出
        python3 -c "import vllm.distributed.kv_transfer.kv_connector.v1.lmcache_connector" || {
            echo "Error: lmcache package not found, please install it: pip install lmcache"
            exit 1
        }
    else
        env_params="${env_params} LMCACHE_CONFIG_FILE=${lmcache_config_path} LMCACHE_USE_EXPERIMENTAL=True"
        lmcache_params="--kv-transfer-config '{\"kv_connector\":\"LMCacheConnector\", \"kv_role\":\"kv_both\"}'"

        # 验证 lmcache 包, 如果导入失败, 则退出
        python3 -c "import lmcache.experimental.cache_engine" || {
            echo "Error: lmcache package not found, please install it: pip install lmcache"
            exit 1
        }
    fi
fi

# build quantization params
quantization_params=""
if [ -n "${quantization}" ]; then
    quantization_params="--quantization ${quantization}"
fi

# build kv-cache-dtype params
kv_cache_dtype_params=""
if [ -n "${kv_cache_dtype}" ] && [ "${kv_cache_dtype}" != "auto" ]; then
    kv_cache_dtype_params="--kv-cache-dtype ${kv_cache_dtype}"
fi

# reasoning mode
# [VLLM DEPRECATED] The `--enable-reasoning` flag is deprecated as of v0.9.0. Use `--reasoning-parser`
#  to specify the reasoning parser backend instead. This flag (`--enable-reasoning`)
#  will be removed in v0.10.0. When `--reasoning-parser` is specified, enable-reasoning is true
reasoning_params=""
if [ "${enable_reasoning}" = "1" ] && [ "reasoning-parser" != "" ]; then
    # if vllm version >= 0.9.0, use reasoning-parser only, otherwise along with enable-reasoning
    if [ "$(echo -e "${vllm_version}\n0.9.0" | sort -V | head -n1)" == "0.9.0" ]; then
        reasoning_params="--reasoning-parser ${reasoning_parser}"
    else
        reasoning_params="--enable-reasoning --reasoning-parser ${reasoning_parser}"
    fi
fi

# control vector adapter
control_vector_params=""
if [ "${enable_control_vector}" = "1" ]; then
    control_vector_params="--enable-control-vector --max-control-vectors ${max_control_vectors} --control-vector-config-path ${control_vector_config_path}"
fi

# generation config
generation_config_params=""
if [ "${generation_config}" != "" ]; then
    if [ "$(echo -e "${vllm_version}\n0.9.0" | sort -V | head -n1)" != "0.9.0" ]; then
        echo "Error: generation-config is not supported in vllm version < 0.9.0, got: ${vllm_version}, please upgrade vllm to higher version"
        exit 1
    fi
    generation_config_params="--generation-config ${generation_config}"
fi

# disable sliding window
disable_sliding_window_params=""
if [ "${disable_sliding_window}" = "1" ]; then
    disable_sliding_window_params="--disable-sliding-window"
fi

# enable multimodal encoder data parallel
enable_multimodal_encoder_data_parallel_params=""
if [ "${enable_multimodal_encoder_data_parallel}" = "1" ]; then
    enable_multimodal_encoder_data_parallel_params="--enable-multimodal-encoder-data-parallel"
fi

# limit mm per prompt
limit_mm_per_prompt_params=""
if [ "${limit_mm_per_prompt}" != "{}" ] && [ "${limit_mm_per_prompt}" != "" ]; then
    # 验证 limit_mm_per_prompt 是否为 json 格式
    if ! echo "${limit_mm_per_prompt}" | python3 -c "import json, sys; json.loads(sys.stdin.read().strip())" > /dev/null 2>&1; then
        echo "Error: limit_mm_per_prompt must be a json format, got: ${limit_mm_per_prompt}"
        echo "Debug: length=${#limit_mm_per_prompt}, last_char='$(echo "${limit_mm_per_prompt}" | tail -c 2)'"
        exit 1
    fi
    limit_mm_per_prompt_params="--limit-mm-per-prompt '${limit_mm_per_prompt}'"
fi

# TODO vllm worker 废弃 --num-gpus, 使用 --tp-size, --pp-size 等替代
# tp size
tp_size_params=""
if [ "${tp_size}" != "1" ]; then
    tp_size_params="--tensor-parallel-size ${tp_size} --num-gpus ${tp_size}"
fi

# dp size
dp_size_params=""
if [ "${dp_size}" != "1" ]; then
    dp_size_params="--data-parallel-size ${dp_size}"
fi

# block size
block_size_params=""
if [ "${block_size}" != "${DEFAULT_BLOCK_SIZE}" ]; then
    block_size_params="--block-size ${block_size}"
fi

# enable log requests
enable_log_requests_params=""
if [ "${enable_log_requests}" = "1" ]; then
    enable_log_requests_params="--enable-log-requests"
fi

# show hidden metrics (deprecated metrics)
# vllm >=0.11.x  需要通过 --show-hidden-metrics-for-version 参数来启用被 renamed 的指标 , 这些指标目前的监控面板正在用, 所以还需要保留
# 这些旧的指标名默认被隐藏了 具体写法看下面
# With 0.11.x you can enable with --show-hidden-metrics-for-version=0.10
# With 0.12.x you can enable with --show-hidden-metrics-for-version=0.11
# This enables deprecated metrics:
#   - vllm:gpu_cache_usage_perc      -> vllm:kv_cache_usage_perc       (deprecated in 0.9.2, TODO: remove in 0.12.0)
#   - vllm:gpu_prefix_cache_queries  -> vllm:prefix_cache_queries      (deprecated in 0.9.2, TODO: remove in 0.12.0)
#   - vllm:gpu_prefix_cache_hits     -> vllm:prefix_cache_hits         (deprecated in 0.9.2, TODO: remove in 0.12.0)
show_hidden_metrics_params=""
if [ -n "${show_hidden_metrics_for_version}" ]; then
    show_hidden_metrics_params="--show-hidden-metrics-for-version=${show_hidden_metrics_for_version}"
fi

# vllm task params
vllm_task_params=""
if [ "${vllm_task}" != "${DEAULT_VLLM_TASK}" ]; then
    if [ "$(echo -e "${vllm_version}\n0.14.0" | sort -V | head -n1)" != "0.14.0" ]; then
        vllm_task_params="--task ${vllm_task}"
    else
        vllm_task_params="--convert ${vllm_task}"
    fi
fi

# Read environment variables to facilitate customizing the startup file path
vllm_worker_launcher_file=${WORKER_VLLM_LAUNCHER_FILE:-/home/homework/FastChat/fastchat/serve/vllm_worker.py}
# Build the command
cmd="${env_params} python3 ${vllm_worker_launcher_file} --host ${host} --port ${port} --no-register \
    --model-path ${model_dir}  --max-model-len ${max_model_len} \
    --gpu-memory-utilization ${gpu_memory_utilization} \
    --multi-token-steps ${multi_token_steps} \
    --max-num-seqs ${max_num_seqs} \
    ${vllm_task_params} \
    ${block_size_params} \
    ${tp_size_params} \
    ${dp_size_params} \
    ${disable_sliding_window_params} \
    ${quantization_params} \
    ${kv_cache_dtype_params} \
    ${apc_params} \
    ${chunked_prefill_params} \
    ${lmcache_params} \
    ${lora_params} \
    ${tool_params} \
    ${reasoning_params} \
    ${control_vector_params} \
    ${trust_remote_code_params} \
    ${generation_config_params} \
    ${enable_multimodal_encoder_data_parallel_params} \
    ${limit_mm_per_prompt_params} \
    ${enable_log_requests_params} \
    ${show_hidden_metrics_params} \
    --served-model-name ${model_name}"

    # --disable-custom-all-reduce \
    # --distributed-executor-backend mp \

# Echo the command
echo "Executing command: ${cmd}"

# Execute the command if not in dry-run mode
if [ "${dry_run:-0}" = "1" ]; then
    echo "Dry run mode: command not executed"
else
    eval "${cmd}"
fi

    # APC 相关
    # --no-enable-prefix-caching \
    # --enable-prefix-caching \

    # CP 相关
    # --no-enable-chunked-prefill \
    # --enable-chunked-prefill --max-num-batched-tokens ${max_num_batched_tokens} \

    # quantization 相关
    # --quantization fp8 \
    # --kv-cache-dtype fp8 \ # v1 暂时不支持 kv-cache-dtype, FA3 除外(H100)
    # --quantization fp8 --kv-cache-dtype fp8 \

    # 多步推理相关
    # --multi-token-steps 1 \
    # --num-scheduler-steps 5 --multi-step-stream-outputs \ # v1 不需要，v0 跟 lora adapter 可能有兼容性问题
