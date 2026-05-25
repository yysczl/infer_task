import copy
import json
import os
import time
import sys
from utils.globals import global_config_origin
from utils.param import serialize_params_to_args, merge_benchmark_params

multi_conversation_config = None
trucate_step = 80 # ai和user算两轮，所以这个值实际为40轮，和poly线上轮次相同
trucate_reserve_step = 40 #保留一半轮次
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "multi_turn/generate_zrole_multi_turn.json"), "r") as f:
    multi_conversation_config = json.load(f)

def process_params2cmd(body_json) -> list[str]:
    body_json.pop("task-type", None)
    body_json.pop("resources", None)
    body_json.pop("envs", None)
    use_multi_turn = body_json.pop("use-multi-turn", None)
    if use_multi_turn:
        return process_multi_turn_params(body_json)

    benchmark_config = copy.deepcopy(global_config_origin.default_benchmark_config)
    for k, v in body_json.items():
        if isinstance(v, dict):
            for k1, v1 in v.items():
                benchmark_config[k][k1] = v1
        else:
            benchmark_config[k] = v

    merge_benchmark_params(benchmark_config)
    benchmark_args = serialize_params_to_args(benchmark_config)
    arg = " ".join(benchmark_args)
    cmd = ['bash', "tasks/benchmark/benchmark.sh", arg]
    return cmd

def process_multi_turn_params(body_json: dict)->list[str]:
    if multi_conversation_config is None:
        return []
    conv_gap = body_json.get("conversation-repeat-time-gap", None)
    avg_input_len = body_json.get("avg-input-len", None)
    avg_output_len = body_json.get("avg-output-len", None)
    num_clients = body_json.get("num-clients", None)
    per_client_completed_conversations = body_json.get("per-client-completed-conversations", None)
    is_trucate = body_json.get("is-trucate", True)
    is_warmup = body_json.get("is-warmup", True)
    num_turns = body_json.get("num-turns", None)
    start_turns = body_json.get("start-turns", 0)
    model = body_json.get("model", None)
    model_name = body_json.get("model-name", None)
    url = body_json.get("url", None)
    output_file = body_json.get("custom-output-file", None)
    endpoint = body_json.get("endpoint", None)
    common_prefix_len = body_json.get("common-prefix-len", None)
    if not conv_gap or not avg_input_len or not avg_output_len or not endpoint or not common_prefix_len\
        or not num_clients or not per_client_completed_conversations or not num_turns or not model or not url:
        return []
    # 强转类型，需要使用运算
    conv_gap = float(conv_gap)
    avg_input_len = int(avg_input_len) - int(common_prefix_len) if common_prefix_len else 0
    avg_output_len = int(avg_output_len)
    num_clients = int(num_clients)
    per_client_completed_conversations = int(per_client_completed_conversations)
    num_turns = int(num_turns) * 2 # 内部turn的含义是ai和user算2轮
    start_turns = int(start_turns) * 2
    common_prefix_len = int(common_prefix_len)

    max_activa_conversations = int(max(per_client_completed_conversations, max(conv_gap, 1))) * num_clients
    num_conversations = max(max_activa_conversations, per_client_completed_conversations * num_clients)
    request_rate = float(1 / conv_gap)
    seed = int(time.time_ns() / 1e9)
    cmds = ["bash", "tasks/benchmark/benchmark.sh", "--use-multi-turn", "--ignore-eos", "--url", url, 
            "--max-active-conversations", f"{max_activa_conversations}", "--model", model, 
            "--num-clients", f"{num_clients}", "--model-name", model_name, "--max-turns", f"{num_turns}", 
            "--max-completed-conversations", f"{per_client_completed_conversations}",
            "--seed", f"{seed}", "--request-rate", f"{request_rate}", "--endpoint", endpoint]
    if output_file is not None:
        cmds.append("--custom-output-file")
        cmds.append(output_file)

    input_config = copy.deepcopy(multi_conversation_config)
    input_config["num_conversations"] = num_conversations
    input_config["prompt_input"]["num_turns"]["value"] = num_turns
    if common_prefix_len > 0:
        input_config["prompt_input"]["common_prefix_num_tokens"] = {
            "distribution": "constant",
            "value": common_prefix_len,
        }

    #计算平均轮次，如果截断取中间值，如果不截断，取总轮次一半，这里轮次指ai和user算一轮
    avg_turn = (trucate_step+trucate_reserve_step) // 4 if is_trucate else (num_turns+start_turns) // 4
    avg_turn_len = avg_input_len // avg_turn
    if avg_output_len >= avg_turn_len:
        print("avg_turn_len is smaller than avg_output_len, please check your input and output length", file=sys.stderr)
        return []
    
    input_turn_len_avg = avg_turn_len - avg_output_len
    input_turn_len_min = max(1, input_turn_len_avg - 10)
    input_turn_len_max = input_turn_len_avg * 2 - input_turn_len_min
    input_config["prompt_input"]["num_tokens"]["min"] = input_turn_len_min
    input_config["prompt_input"]["num_tokens"]["max"] = input_turn_len_max

    output_turn_len_min = max(1, avg_output_len-10)
    output_turn_len_max = avg_output_len * 2 - output_turn_len_min
    input_config["prompt_output"]["num_tokens"]["min"] = output_turn_len_min
    input_config["prompt_output"]["num_tokens"]["max"] = output_turn_len_max

    cmds.extend(["--input-json-config", json.dumps(input_config)])
    
    if start_turns != 0:
        cmds.extend(["--start-turns", f"{start_turns}"])
    if is_trucate:
        cmds.extend(["--truncate-step", f"{trucate_step}", "--truncate-reserve-turns", f"{trucate_reserve_step}"])
    if is_warmup:
        cmds.append("--warmup-step")
    
    return cmds