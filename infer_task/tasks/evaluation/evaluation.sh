#!/bin/sh

set -ex

echo "running evaluation, params: $*'"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True # opt gpu memory

LMEVAL_LOG_LEVEL=ERROR python tasks/evaluation/custom_lm_eval.py $@

# lm_eval --model vllm --model_args pretrained=${model_dir},add_bos_token=True,gpu_memory_utilization=0.9,tensor_parallel_size=2 \
#     --batch_size auto --max_batch_size 8 --limit 200 \
#     --task gsm8k --num_fewshot=5