#!/bin/sh

set -ex

cd "$(dirname "$0")"

# 启动代理服务
python3 proxy_server.py "$@"
