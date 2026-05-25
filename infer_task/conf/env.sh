export CUDA_NUM_DEVICES=0,1
export RAY_WORKER_NODE_RESOURCE_TYPE=base@quantization_llmcompressor
export RAY_WORKER_LLM_VERSION=vllm-0100
export HEAD_ADDRESS=0.0.0.0:9860
export CLUSTER=ali