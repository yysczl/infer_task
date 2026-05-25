#!/bin/sh

set -ex

# task依赖于FastChat中的单元测试，因此对应的运行代码在其中开发

print_usage() {
    echo "Usage: $0 [options]"
    echo "Options:"
    echo "  --server-type             Server Type (api or worker)"
    echo "  --server                  Server address to be tested"
    echo "  --business                Server Buisiness (zlm or zrole)"
    echo "  --result-file             Result file name"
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
            --server)
                server="$2"
                shift 2
                ;;
            --server-type)
                server_type="$2"
                shift 2
                ;;
            --business)
                business="$2"
                shift 2
                ;;
            --result-file)
                result_file="$2"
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

check_params() {
    local valid_server_type=0
    for stype in "api" "worker"; do
        if [ "${stype}" = "${server_type}" ]; then
            valid_server_type=1
            break
        fi
    done
    if [ "${valid_server_type}" -eq 0 ]; then
        echo "Error: unknown server type: ${server_type}"
        exit 1
    fi

}

parse_args "$@"

check_params

business_params=""
if [ -n "${business}" ] && [ "${business}" != "all" ] ; then
    business_params="-k ${business}"
fi

result_params=""
if [ -n "${result_file}" ]; then
    result_params="> ${result_file} 2>&1"
fi

cd /home/homework/infer_api/FastChat/tests

if [ "${server_type}" = "api" ]; then
    eval "pytest ${business_params} --server ${server} test_units.py ${result_params}"
elif [ "${server_type}" = "worker" ]; then
    echo "pytest ${business} --server ${server} test_worker_units.py > ${result_params}"
else
    echo "Error: Unknown server type: ${server_type}"
    print_usage
    exit 1
fi