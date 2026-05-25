import pytest
import config

def pytest_addoption(parser):
    parser.addoption(
        "--server", action="store", default="http://localhost:8080", help="server url, http://xxxx"
    )
    parser.addoption(
        "--serve-mode", action="store", default="online", help="online or local serve type(working in test_worker_units.py), online mode will check more field to ensure correct online response."
    )
    parser.addoption(
        "--server-type", action="store", default="openai-api", help="server type, openai-api or vllm-worker"
    )
    parser.addoption(
        "--enable-reasoning", action="store_true", default=False, help="Is the launched inference service supporting reasoning mode"
    )
    parser.addoption(
        "--model-name", action="store", default="fake_model_v1.0.0", help="model name to use for testing"
    )
    # thinking_start_token, thinking_end_token = "<think>", "</think>"
    # thinking_start_token, thinking_end_token = "<seed:think>", "</seed:think>"
    # thinking_start_token, thinking_end_token = "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>"
    parser.addoption(
        "--thinking-start-token", action="store", default="<think>", help="thinking start token for testing"
    )
    parser.addoption(
        "--thinking-end-token", action="store", default="</think>", help="thinking end token for testing"
    )

@pytest.fixture(scope="session", autouse=True)
def set_server(request):
    server = request.config.getoption("--server")
    serve_mode = request.config.getoption("--serve-mode")
    server_type = request.config.getoption("--server-type")
    model_name = request.config.getoption("--model-name")
    config.SERVER = server
    config.SERVE_MODE = serve_mode
    config.SERVER_TYPE = server_type
    config.MODEL_NAME = model_name
    config.REASON_MODE = request.config.getoption("--enable-reasoning")
    config.THINKING_START_TOKEN = request.config.getoption("--thinking-start-token")
    config.THINKING_END_TOKEN = request.config.getoption("--thinking-end-token")
    print(f"[Fixture] set server as {config.SERVER}, serve mode as {config.SERVE_MODE}, model name as {config.MODEL_NAME}")