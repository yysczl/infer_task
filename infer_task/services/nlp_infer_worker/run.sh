#!/bin/bash

set -ex

echo "inital INFER_ envs: $(env | grep INFER_ | tr '\n' ' ')"
echo

# 支持从配置中心的 /home/homework/conf/env.sh 中获取环境变量
if [ -f ${ENV_SH:-/home/homework/conf/env.sh} ]; then
    source ${ENV_SH:-/home/homework/conf/env.sh}
    echo "env.sh loaded, INFER_ envs: $(env | grep INFER_ | tr '\n' ' ')"
    echo
fi

# 导出 INFER_PARAMS_JSON_FILE 环境变量，供 vllm_worker.py 读取配置文件路径
export INFER_PARAMS_JSON_FILE=${INFER_PARAMS_JSON_FILE:-./infer_params.json}
echo "INFER_PARAMS_JSON_FILE: $INFER_PARAMS_JSON_FILE"

# Build the command with resolved environment variables
COMMAND="bash ${VLLM_WORKER_LAUNCHER_SH:-/home/homework/FastChat/fastchat/serve/vllm_worker_launcher.sh} \
    --port ${PORT:-8080} \
    --model-dir ${MODEL_DIR:-/home/homework/model_weights} --model-name ${MODEL_ID:-unknown} --max-model-len ${MODEL_MAX_LEN:-4096}"
echo "start vllm_worker_launcher.sh: $COMMAND"
echo

# Execute the command
eval "$COMMAND"
