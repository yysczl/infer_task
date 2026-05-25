rm -f log_*

qps="4 5 6 7 8"
server="http://0.0.0.0:8013"

for q in $qps
do
    python3 test_build_request_api_loop.py --server $server --request-mode qps --request-rate $q --num-prompts 500 >> log.nocaching.qps.4090.2
done


