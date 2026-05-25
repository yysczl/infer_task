#!/bin/bash
set -ex

source=""
target=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        -s|--source)
            source="$2"
            shift 2
            ;;
        -t|--target)
            target="$2"
            shift 2
            ;;
        *)
            echo "未知参数: $1"
            exit 1
            ;;
    esac
done

echo "开始同步"

ossutil cp --maxdownspeed 51200 -r -f "${source}" "${target}"

echo "同步完成"
