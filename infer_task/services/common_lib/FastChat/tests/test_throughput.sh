rm -f log_*

thread=32
tokenizer="/nfs-nlp-ali/ray_train/pretrain_model/Qwen1.5-1.8B"

while (( i < thread))
do
    ((i++))
    
    # for real cases
    nohup python3 test_build_request_api_real.py --server http://0.0.0.0:8097 \
	    				 	  --model-name zroleplay \
	   				          --test-file ./zrole_1w.csv \
					       	  --tokenizer ${tokenizer} \
						  --max-tokens 128 > log_${i} 2>&1 &
						  # --adapter-name adapter-v1.1.0
done



# for fixed QPS test
#i=0
#total=$(( i + 1000000 ))
#server="http://0.0.0.0:8246"

#while (( i < total))
#do
#    ((i++))
#    nohup python3 test_build_request_api.py --server ${server} --server-type zrole --api-type chat --duration 10s >> benchmark_api.log 2>&1 <&- &
#    sleep 0.1
#done
