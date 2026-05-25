#!/bin/sh
set -ex

print_usage() {
    echo "Usage: $0 [options]"
    echo "Options:"
    echo "  --port            node connect port, use (ali or ks)"
    echo "  --dashboard-port   dashboard port"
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
            --port)
                port="$2"
                shift 2
                ;;
            --dashboard-port)
                dashboard_port="$2"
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

RAY_kill_child_processes_on_worker_exit_with_raylet_subreaper=true ray start --head --port=${port} --num-gpus=0 --num-cpus=20 --dashboard-port=${dashboard_port}
