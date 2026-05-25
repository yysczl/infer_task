i=0
total=$(( i + 10 ))

# watch -n 0.1 "ps -ef | grep -v watch | grep -v grep | grep test_build_request | wc -l"
# cat benchmark_api.log | grep -Pv "^$" | grep -v "INFO" | grep -v WARNING | wc -l
# tail -f benchmark_api.log | grep -Pv "^$" | grep -v "INFO"

# server="http://10.106.240.11:8180"
# server="http://zlminferapi.zuoyebang.cc"
server="http://10.33.5.39:8180"
# server="http://10.32.154.42:8099"
worker_server="http://10.106.240.11:8108"

work_dir=/nfs-nlp-ali/dev/ryan/llm/zlm_infer_worker/FastChat/tests

while (( i < total))
do
    ((i++))

    echo ""

    echo "ROUND ${i}/${total} - START"
    echo -n "ready, "
    nohup python3 ${work_dir}/test_build_request_ready.py --server ${worker_server} --id "${i}0" >> benchmark_api_openai.log 2>&1 <&- &

    # if [[ $(( i % 5)) -eq 0 ]]; then
    #     echo -n "20s, "
    # nohup python3 ${work_dir}/test_build_request_api.py --server ${server} --api-type text --duration 20s --id "${i}0" >> benchmark_api_openai.log 2>&1 <&- &
    # nohup bash curl_worker_count_token.sh >> benchmark_api_openai.log 2>&1 <&- &
    #     sleep 0.01
    # fi

    # echo -n "2s, "
    # nohup python3 ${work_dir}/test_build_request_api_openai.py --server ${server} --api-type chat --duration 2s --id "${i}1" >> benchmark_api_openai.log 2>&1 <&- &
    # # nohup bash curl_worker_count_token.sh >> benchmark_api.log 2>&1 <&- &
    # sleep 1

    echo -n "5s, "
    nohup python3 ${work_dir}/test_build_request_api.py --server ${server} --api-type chat --duration 5s --id "${i}1" >> benchmark_api_openai.log 2>&1 <&- &
    # nohup bash curl_worker_count_token.sh >> benchmark_api.log 2>&1 <&- &
    sleep 1

    echo -n "10s, "
    nohup python3 ${work_dir}/test_build_request_api_openai.py --server ${server} --api-type text --duration 10s --id "${i}2" >> benchmark_api_openai.log 2>&1 <&- &
    # nohup bash curl_worker_count_token.sh >> benchmark_api.log 2>&1 <&- &
    sleep 1

    echo -n "10s, "
    nohup python3 ${work_dir}/test_build_request_api_openai.py --server ${server} --api-type chat --duration 10s --id "${i}3" >> benchmark_api_openai.log 2>&1 <&- &
    # nohup bash curl_worker_count_token.sh >> benchmark_api.log 2>&1 <&- &
    sleep 1

    echo "ROUND ${i}/${total} - FINISH"

done
