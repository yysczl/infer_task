#!/bin/sh
echo "benchmark task running! params: $*"

use_multi_turn=0
if [ "$1" == "--use-multi-turn" ]; then
    shift
    use_multi_turn=1
fi

if [ $use_multi_turn -eq 1 ]; then
    echo "multi turn mode"
    #python benchmark_serving_multi_turn.py --input-file generate_zrole_multi_turn.json --max-active-conversations 128 --url http://10.33.5.86:14546 --model /nfs-znzt-sfgc-alibj/sunxinkai/repo/online/worker_ssh/3/zrole_model/pytorch_model_fp8_full --num-clients 32 --truncate-step 80 --truncate-reserve-turns 40 --start-turns 40 --ignore-eos --request-rate 0.5
    python tasks/benchmark/multi_turn/benchmark_serving_multi_turn.py "$@"
else
    echo "single turn mode"
    python tasks/benchmark/benchmark_serving.py $@
fi