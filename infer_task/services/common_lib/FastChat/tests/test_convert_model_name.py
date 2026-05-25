import sys
import os
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../')))
os.environ["PROMETHEUS_MULTIPROC_DIR"] = "/tmp"

from fastchat.serve.openai_api_server import convert_model_name

@pytest.mark.parametrize(
    "input,expected",
    [
        pytest.param(["zlm-v1.1.2", None], ["zlm-v1.1.2", None]), 
        pytest.param(["zlm-v1.1.2/test all", None],["zlm-v1.1.2/test all", None]), 
        pytest.param(["zlm-v1.1.2#adapter-v1.0", None],["zlm-v1.1.2", "adapter-v1.0"]),
        pytest.param(["zlm-v1.1.2#adapter-v1.0/test all", None], ["zlm-v1.1.2/test all", "adapter-v1.0"]), 
        pytest.param(["zlm-chat-v1.1.2", None], ["zlm-chat-v1.1.2", None]), 
        pytest.param(["zlm-chat-v1.1.2", "adapter-v1"], ["zlm-chat-v1.1.2", "adapter-v1"]), 
        pytest.param(["zlm-chat-v1.1.2/chat day", None], ["zlm-chat-v1.1.2/chat day", None]), 
        pytest.param(["zlm-chat-v1.1.2#adpaternew-v1.0", None], ["zlm-chat-v1.1.2", "adpaternew-v1.0"]), 
        pytest.param(["zlm-chat-v1.1.2#adpaternew-v1.0/chat day", None], ["zlm-chat-v1.1.2/chat day", "adpaternew-v1.0"]), 
        pytest.param(["zroleplay/ all new", None], ["zroleplay/ all new", None]), 
        pytest.param(["zroleplay#adp-v8.1.1/ all new", None], ["zroleplay/ all new", "adp-v8.1.1"]), 
        pytest.param(["zroleplay#adp-v8.1.1/ all new", "test"], ["zroleplay/ all new", "adp-v8.1.1"]), 
        pytest.param(["zlm-chat-v1.1.2#adpaternew-v1.0/#dokc", None], ["zlm-chat-v1.1.2#adpaternew-v1.0/#dokc", None]), #异常case
        pytest.param(["zlm-chat-v1.1.2#adpaternew-v1.0/chat day/ pik", None], ["zlm-chat-v1.1.2/chat day/ pik", "adpaternew-v1.0"]), ## 多 / ，预期可以返回
        pytest.param(["zlm-chat-v1.1.2#adpaternew-v1.0/@$chat day^/*()%", None], ["zlm-chat-v1.1.2/@$chat day^/*()%", "adpaternew-v1.0"]),
        pytest.param(["zroleplay#", None],["zroleplay", ""]),
        pytest.param(["zroleplay#/", None], ["zroleplay/", ""]),
        pytest.param(["zroleplay#zroleplay/", None], ["zroleplay/", "zroleplay"]),
    ],
)
def test_convert_model_name(input, expected):
    output = convert_model_name(input[0], input[1])
    assert output[0] == expected[0]
    assert output[1] == expected[1]