#!/bin/bash
set -ex

fetch_method=""

# fetch method first 
while [[ $# -gt 0 ]]; do
    case "$1" in
        --fetch-source)
            fetch_method="$2"
            shift 2
            break
            ;;
        *)
            echo "未知参数: $1"
            exit 1
            ;;
    esac
done

echo "fetch method: ${fetch_method}"

if [ "$fetch_method" = "oss" ]; then 
    bash tasks/remote_fetch_model/oss_model.sh "$@"
elif [ "$fetch_method" = "git" ]; then
    bash tasks/remote_fetch_model/git_model.sh "$@"
else
    echo "unknown fetch method"
    exit 1
fi

echo "fetch model done"