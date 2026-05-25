SERVER="http://localhost:8080"
SERVE_MODE="online"
SERVER_TYPE="openai-api"
REASON_MODE=False
MODEL_NAME="fake_model_v1.0.0"
THINKING_START_TOKEN="<think>"
THINKING_END_TOKEN="</think>"

def build_server_url():
    if SERVER_TYPE == "openai-api":
        return f"{SERVER}/openai/v1"
    elif SERVER_TYPE == "vllm-worker":
        return f"{SERVER}/"
    else:
        raise ValueError(f"Invalid server type: {SERVER_TYPE}")


def get_zlm_model_name():
    """获取 zlm 模型名称，优先使用 --model-name 参数，否则使用默认值 'zlm-'"""
    if MODEL_NAME and MODEL_NAME != "fake_model_v1.0.0":
        return MODEL_NAME
    return 'zlm-'
