rm -f log_*


session_cnts="64"
threads="8 16 32 40"

server="http://0.0.0.0:8011"
for session_cnt in $session_cnts
do
    for thread in $threads
    do
        python3 test_build_request_api_loop.py --server $server --session-cnt $session_cnt --thread $thread --loop-cnt 200 >> log.nocaching.A100
    done
done


