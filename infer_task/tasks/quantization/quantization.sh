#!/bin/sh

set -ex

cd /home/homework/

quantization="fp8"
params=$@

while [[ $# -gt 0 ]]; do
    case $1 in
    --quantization|-q)
        if [ -z "$2" ] || [[ "$2" == --* ]]; then
            echo "Error: --quantization/-q requires a value"
        fi
        quantization="$2"
        break
        ;;
    *)
        shift
        ;;
    esac
done


if [ ${quantization} == "fp8_full" ]; then
    bash tasks/quantization/vllm_autofp8.sh ${params}
else
    if [ -d "/tmp/quant" ]; then
        cd /tmp/quant
        bash ./vllm_quantization.sh ${params}
    else
        echo "use autoplatform quant shell"
        cd /home/homework/tasks/quantization
        bash ./vllm_quantization.sh ${params}
    fi
fi
