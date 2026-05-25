#!/bin/sh

set -ex

cd /home/homework/services/common_lib

DEV_MODE=0
# for local testing
if [ "${DEV_MODE}" = "1" ]; then
    /bin/sh -c "while sleep infinity; do :; done"
    exit
fi

# PROMETHEUS 支持多进程采集
# See https://prometheus.github.io/client_python/multiprocess/
# prometheus_dir=
prometheus_dir=${API_PROMETHEUS_DIR:-/tmp/prometheus_data}
if [[ -n "${prometheus_dir}" ]]; then
    if [[ -d "${prometheus_dir}" ]]; then
        rm -rf ${prometheus_dir}
    fi
    mkdir -p ${prometheus_dir}
    export PROMETHEUS_MULTIPROC_DIR=${prometheus_dir}
fi

if [ -n "${2}" ]; then
    python3 ${1} ${2}
else
    python3 /home/homework/services/common_lib/FastChat/fastchat/serve/zlm_api_server.py ${1}
fi
