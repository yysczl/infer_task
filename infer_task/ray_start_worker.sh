#!/bin/sh
set -ex

print_usage() {
    echo "Usage: $0 [options]"
    echo "Options:"
    echo "  --cluster            node cluster, use (ali or ks)"
    echo "  --cuda               available gpu ids, use comma split"
    echo "  --head-address       head node address (ip:port)"
    echo "  --gpu-type           type of gpu, please have 'gpu_' prefix"
}

parse_args() {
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
            --cluster)
                cluster="$2"
                shift 2
                ;;
            --cuda)
                cuda="$2"
                shift 2
                ;;
            --head-address)
                head_address="$2"
                shift 2
                ;;
            --gpu-type)
                gpu_type="$2"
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
parse_args "$@"

if [ -z "${head_address}" ]; then
    print_usage
    exit 1
fi

if [[ "${gpu_type}" != "gpu_"* ]]; then
    print_usage
    exit 1
fi

export RAY_kill_child_processes_on_worker_exit_with_raylet_subreaper=true
export CUDA_VISIBLE_DEVICES="${cuda}"
export RAY_CUDA_VISIBLE_DEVICES="${cuda}"

# ip similar with ray
ipaddr=$(python3 -c 'import socket; s=socket.socket(); s.connect(("8.8.8.8", 53)); print(s.getsockname()[0]); s.close()')
echo "Using the only available IP address: $ipaddr"

IFS=',' read -r -a array <<< "${CUDA_VISIBLE_DEVICES}"
declare -a gpu_list=()
for item in "${array[@]}"; do
    gpu_list+=("gpu_device_${ipaddr}_$item")
done
origin_resources=""
gpu_len=${#gpu_list[@]}
if [ -n "${gpu_type}" ]; then
    origin_resources+="\"$gpu_type\":$gpu_len"
fi
origin_resources+=",\"${ipaddr}\":100"

if [ "$gpu_len" -gt 0 ]; then
    origin_resources+=","
    for (( i=0; i<gpu_len; i++ )); do
        key="${gpu_list[$i]}"
        value="1"
        origin_resources+="\"$key\":$value"
        if [ $i -lt $((gpu_len-1)) ]; then
            origin_resources+=","
        fi
    done
fi

if [ -n "${RAY_WORKER_NODE_RESOURCE_TYPE}" ]; then
    origin_resources+=",\"${RAY_WORKER_NODE_RESOURCE_TYPE}\":100"
fi
if [ -n "${RAY_WORKER_LLM_VERSION}" ]; then
    origin_resources+=",\"${RAY_WORKER_LLM_VERSION}\":100"
fi
if [ -n "${cluster}" ]; then
    origin_resources+=",\"${cluster}\":100"
fi
resources='{'"${origin_resources}"'}'

echo "ray start --address=${head_address} --resources=${resources} --num-gpus=${gpu_len}"
ray start --address=${head_address} --resources=${resources} --num-cpus=20 --num-gpus=${gpu_len}
