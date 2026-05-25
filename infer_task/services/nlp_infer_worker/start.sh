#!/bin/sh
set -ex

# export CUDA_VISIBLE_DEVICES=${1}

# cd /home/homework/services/common_lib

# PROMETHEUS 支持多进程采集
# See https://prometheus.github.io/client_python/multiprocess/
# prometheus_dir=
prometheus_dir=/tmp/prometheus_data
if [[ -n "${prometheus_dir}" ]]; then
    if [[ -d "${prometheus_dir}" ]]; then
        rm -rf ${prometheus_dir}
    fi
    mkdir -p ${prometheus_dir}
    export PROMETHEUS_MULTIPROC_DIR=${prometheus_dir}
fi

# 指定 vllm 日志输入为 json 格式
# see https://docs.vllm.ai/en/latest/getting_started/examples/logging_configuration.html
# vllm_logging_config=
vllm_logging_config=/home/homework/services/common_lib/FastChat/fastchat/serve/vllm_logging_config.json
if [[ -n "${vllm_logging_config}" &&  -f "${vllm_logging_config}" ]]; then
    export VLLM_CONFIGURE_LOGGING=1
    export VLLM_LOGGING_CONFIG_PATH=${vllm_logging_config}
fi

# export VLLM_ENGINE_ITERATION_TIMEOUT_S=90 # see https://github.com/vllm-project/vllm/issues/5060#issuecomment-2335142065
# vllm backend
# export VLLM_ATTENTION_BACKEND=${2}
# export VLLM_ATTENTION_BACKEND=FLASH_ATTN
# export VLLM_ATTENTION_BACKEND=FLASHINFER && export VLLM_FLASHINFER_FORCE_TENSOR_CORES=1

if [ -n "${2}" ]; then
    python3 ${1} ${2}
else
    python3 /home/homework/services/common_lib/FastChat/fastchat/serve/vllm_worker.py ${1}
fi

    # --num-scheduler-steps 5 --multi-step-stream-outputs \
    # --quantization fp8 --kv-cache-dtype fp8 \
    # --quantization fp8 \