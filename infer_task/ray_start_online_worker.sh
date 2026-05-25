#!/bin/bash
set -ex

print_usage() {
    echo "Usage: $0 [options]"
    echo "Options:"
    echo "  --cluster            node cluster, input (ali/ks) or use env CLUSTER"
    echo "  --cuda               available gpu ids, use comma split, input or use env CUDA_NUM_DEVICES"
    echo "  --head-address       head node address (ip:port), input or use env HEAD_ADDRESS"
    echo "  --gpu-type           type of gpu, please have 'gpu_' prefix, input or use env GPU_TYPE"
    echo "  --pod-type           type of pod, only 'local' and online, default: local"
}

parse_args() {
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
            --pod-type)
                pod_type="$2"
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

default_pre_ip="10.33"
default_post_ip="5.86"
head_address=${head_address:-${HEAD_ADDRESS:-"${default_pre_ip}.${default_post_ip}:7860"}}
cuda=${cuda:-${CUDA_NUM_DEVICES:-"0"}}
gpu_type=${gpu_type:-${GPU_TYPE:-"gpu_4090"}}
cluster=${cluster:-${CLUSTER:-""}}
pod_type=${pod_type:-${POD_TYPE:-"local"}}

if [ -z "${head_address}" ]; then
    print_usage
    exit 1
fi

if [[ "${gpu_type}" != "gpu_"* ]]; then
    print_usage
    exit 1
fi

if [ -z "${cluster}" ]; then
    print_usage
    exit 1
fi

if [ -n "${IS_PRODUCT+x}" ] && [ "$IS_PRODUCT" = "1" ]; then
    echo "product env"
    pod_type="online"
fi

export RAY_kill_child_processes_on_worker_exit_with_raylet_subreaper=true
export CUDA_VISIBLE_DEVICES="${cuda}"
export RAY_CUDA_VISIBLE_DEVICES="${cuda}"

# ip similar with ray
ipaddr=$(python3 -c 'import socket; s=socket.socket(); s.connect(("8.8.8.8", 53)); print(s.getsockname()[0]); s.close()')
pod_id=$(python3 -c 'import uuid; print(uuid.uuid4())')
echo "Using the only available IP address: $ipaddr, pod id: ${pod_id}"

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
origin_resources+=",\"pod_id_${pod_id}\":100"
origin_resources+=",\"${pod_type}\":100"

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
    IFS='@' read -ra RESOURCE_TYPES <<< "$RAY_WORKER_NODE_RESOURCE_TYPE"
    for res in "${RESOURCE_TYPES[@]}"; do
        res=$(echo "$res" | xargs)
        if [ -n "$res" ]; then
            origin_resources+=",\"${res}\":100"
        fi
    done
fi

if [ -n "${RAY_WORKER_LLM_VERSION}" ]; then
    origin_resources+=",\"${RAY_WORKER_LLM_VERSION}\":100"
fi
if [ -n "${cluster}" ]; then
    origin_resources+=",\"${cluster}\":100"
fi
resources='{'"${origin_resources}"'}'

# node port config
# All Nodes
# --node-manager-port: Raylet port for node manager. Default: Random value.
# --object-manager-port: Raylet port for object manager. Default: Random value.
# --runtime-env-agent-port: Raylet port for runtime env agent. Default: Random value.

# The node manager and object manager run as separate processes with their own ports for communication.

# The following options specify the ports used by dashboard agent process.

# --dashboard-agent-grpc-port: The port to listen for grpc on. Default: Random value.
# --dashboard-agent-listen-port: The port to listen for http on. Default: 52365.
# --metrics-export-port: The port to use to expose Ray metrics. Default: Random value.

# The following options specify the range of ports used by worker processes across machines. All ports in the range should be open.

# --min-worker-port: Minimum port number for the worker to bind to. Default: 10002.
# --max-worker-port: Maximum port number for the worker to bind to. Default: 19999.

# Port numbers are how Ray differentiates input and output to and from multiple workers on a single node. Each worker takes input and gives output on a single port number. 
# Therefore, by default, there’s a maximum of 10,000 workers on each node, irrespective of number of CPUs.

# In general, you should give Ray a wide range of possible worker ports, in case any of those ports happen to be in use by some other program on your machine. 
# However, when debugging, it’s useful to explicitly specify a short list of worker ports such as --worker-port-list=10000,10001,10002,10003,10004 Note that this practice limits the number of workers, just like specifying a narrow range.


if [ -n "${IS_PRODUCT}" ] && [ "${IS_PRODUCT}" = "1" ]; then
    echo "ray start --address=${head_address} --resources=${resources} --num-gpus=${gpu_len}"
    ray start \
    --address="${head_address}" \
    --resources="${resources}" \
    --num-cpus=4 \
    --num-gpus="${gpu_len}"
    # --node-manager-port=8001 \
    # --object-manager-port=8001 \
    # --runtime-env-agent-port=8003 \
    # --dashboard-agent-grpc-port=8004 \
    # --dashboard-agent-listen-port=8005 \
    # --metrics-export-port=8006 \
    # --min-worker-port=8010 \
    # --max-worker-port=8050
else
    echo "ray start --address=${head_address} --resources=${resources} --num-gpus=${gpu_len}"
    ray start --address=${head_address} --resources=${resources} --num-cpus=20 --num-gpus=${gpu_len}
fi
