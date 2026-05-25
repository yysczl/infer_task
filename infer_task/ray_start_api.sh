#!/bin/sh
set -ex


print_usage() {
    echo "Usage: $0 [options]"
    echo "Options:"
    echo "  --head-address       head node address (ip:port)"
    echo "  --cluster            node cluster (ali or ks)"
}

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
            --head-address)
                head_address="$2"
                shift 2
                ;;
            --cluster)
                cluster="$2"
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
    echo "Please add head node address"
    print_usage
    exit 1
fi

if [ -z "${cluster}" ]; then
    echo ""
    print_usage
    exit 1
fi
resources="\"net-accessible\":100"
resources+=",\"${cluster}\":100"
final_resources="{${resources}}"
RAY_kill_child_processes_on_worker_exit_with_raylet_subreaper=true ray start --address=${head_address} --num-gpus=0 --num-cpus=20 --resources="${final_resources}"
