import logging
import os
import pytest
import sys
from unittest.mock import MagicMock

from fastchat.serve.vllm_worker import VLLMWorker, TrackedSourceFields, FieldSource

# NOTE: Test methods, construct a worker container and run next command:
# PROMETHEUS_MULTIPROC_DIR=./tests pytest -vvv tests/test_worker_params.py

@pytest.fixture
def handler_with_infer_params():
    handler = VLLMWorker(
        controller_addr="",
        worker_addr="",
        worker_id="",
        model_path="",
        model_names="test-model",
        limit_worker_concurrency=1,
        no_register=True,
        llm_engine=MagicMock(),
        conv_template="",
        multi_token_steps=1,
        enable_lora=False,
        enable_reasoning=False,
        reasoning_parser=None,
        enable_control_vector=False,
        control_vector_config_path="",
        adapter_names="",
        lora_paths="",
        metrics=MagicMock(),
        infer_params=MagicMock()
    )
    handler.infer_params = {
        "normal": {
            "1": {
                "temperature": 1.2,
                "top_p": 0.7,
                "frequency_penalty": 0.0,
                "presence_penalty": 0.1,
                "repetition_penalty": 1.0,
            },
            "OTHER": {
                "temperature": 1.0,
                "top_p": 0.7,
                "frequency_penalty": 0.1,
                "presence_penalty": 0.1,
            }
        },
        "default": {
            "OTHER": {
                "temperature": 1.0,
                "top_p": 0.7,
                "frequency_penalty": 0.1,
                "presence_penalty": 0.1,
            }
        }
    }

    return handler


def test_default_params(handler_with_infer_params, mocker):
    """测试仅使用默认参数"""
    mocker.patch.dict(os.environ, {}, clear=True)
    result = handler_with_infer_params.build_and_check_tracked_params(
        request_model_name="test-model",
        system_ext=None,
        params={}
    )
    assert result.top_k == -1
    assert result.presence_penalty == 0.0
    assert result.repetition_penalty == 1.0
    assert result.temperature == 1.0
    assert result.frequency_penalty == 0.0
    assert result.top_p == 1.0


def test_request_params_override(handler_with_infer_params, mocker):
    """测试 request 参数覆盖默认值"""
    mocker.patch.dict(os.environ, {}, clear=True)
    params = {
        "top_k": "50",
        "temperature": "0.7",
        "repetition_penalty": "1.5",
        "frequency_penalty": 0.0
    }
    result = handler_with_infer_params.build_and_check_tracked_params(
        request_model_name="test-model",
        system_ext=None,
        params=params
    )
    assert result.top_k == 50
    assert result.temperature == 0.7
    assert result.repetition_penalty == 1.5
    assert result.repetition_penalty_source == FieldSource.REQUEST
    assert result.presence_penalty == 0.0  # 未提供，保持默认
    assert result.presence_penalty_source == FieldSource.DEFAULT
    assert result.frequency_penalty == 0.0
    assert result.frequency_penalty_source == FieldSource.REQUEST


def test_env_params_override(handler_with_infer_params, mocker):
    """测试 env 参数覆盖 request/default"""
    mocker.patch.dict(os.environ, {
        "INFER_TEMPERATURE": "0.9",
        "PRESENCE_PENALTY": "0.6"
    })
    params = {"temperature": "0.5"}
    result = handler_with_infer_params.build_and_check_tracked_params(
        request_model_name="test-model",
        system_ext=None,
        params=params
    )
    assert result.temperature == 0.9
    assert result.temperature_source == FieldSource.ENVIRONMENT
    assert result.presence_penalty == 0.6
    assert result.presence_penalty_source == FieldSource.ENVIRONMENT
    assert result.top_k == -1
    assert result.top_k_source == FieldSource.DEFAULT


def test_infer_params_file_override(handler_with_infer_params, mocker):
    """测试 infer_params_file (system_ext) 覆盖"""
    mocker.patch.dict(os.environ, {}, clear=True)
    system_ext = {"chat_mode": "normal", "language": "1"}
    result = handler_with_infer_params.build_and_check_tracked_params(
        request_model_name="test-model",
        system_ext=system_ext,
        params={}
    )
    assert result.temperature == 1.2
    assert result.presence_penalty == 0.1
    assert result.frequency_penalty == 0.0 # 零值也会赋值
    assert result.temperature_source == FieldSource.INFER_PARAMS_FILE
    assert result.top_k == -1
    assert result.top_k_source == FieldSource.DEFAULT
    assert result.repetition_penalty == 1.0
    assert result.repetition_penalty_source == FieldSource.INFER_PARAMS_FILE


def test_infer_params_fallback_to_OTHER(handler_with_infer_params, mocker):
    """测试 language 不匹配时 fallback 到 OTHER"""
    mocker.patch.dict(os.environ, {}, clear=True)
    system_ext = {"chat_mode": "normal", "language": "10"}
    result = handler_with_infer_params.build_and_check_tracked_params(
        request_model_name="test-model",
        system_ext=system_ext,
        params={}
    )
    assert result.temperature == 1.0
    assert result.temperature_source == FieldSource.INFER_PARAMS_FILE
    assert result.presence_penalty == 0.1
    assert result.presence_penalty_source == FieldSource.INFER_PARAMS_FILE
    assert result.repetition_penalty == 1.0
    assert result.repetition_penalty_source == FieldSource.DEFAULT

def test_infer_params_fallback_to_chat_mode_default(handler_with_infer_params, mocker):
    """测试 language 不匹配时 fallback 到 OTHER"""
    mocker.patch.dict(os.environ, {}, clear=True)
    system_ext = {"chat_mode": "unknow", "language": "10"}
    result = handler_with_infer_params.build_and_check_tracked_params(
        request_model_name="test-model",
        system_ext=system_ext,
        params={}
    )
    assert result.temperature == 1.0
    assert result.temperature_source == FieldSource.INFER_PARAMS_FILE
    assert result.presence_penalty == 0.1
    assert result.presence_penalty_source == FieldSource.INFER_PARAMS_FILE
    assert result.repetition_penalty == 1.0
    assert result.repetition_penalty_source == FieldSource.DEFAULT

def test_repetition_penalty_out_of_range_raises(handler_with_infer_params, mocker):
    """测试 repetition_penalty 超出 (0, 2] 抛异常"""
    mocker.patch.dict(os.environ, {}, clear=True)

    with pytest.raises(ValueError, match=r"repetition_penalty must be in \(0, 2\]"):
        handler_with_infer_params.build_and_check_tracked_params(
            request_model_name="test-model",
            system_ext=None,
            params={"repetition_penalty": "2.1"}
        )

    with pytest.raises(ValueError, match=r"repetition_penalty must be in \(0, 2\]"):
        handler_with_infer_params.build_and_check_tracked_params(
            request_model_name="test-model",
            system_ext=None,
            params={"repetition_penalty": "0.0"}
        )


def test_warnings_on_small_temperature_or_top_p(handler_with_infer_params, mocker):
    """测试 temperature 或 top_p 过小时触发 warning"""
    mocker.patch.dict(os.environ, {}, clear=True)
    mock_logger = mocker.patch("fastchat.serve.vllm_worker.logger")  # 替换为实际 logger 路径

    handler_with_infer_params.build_and_check_tracked_params(
        request_model_name="test-model",
        system_ext=None,
        params={"temperature": "1e-6", "top_p": "1e-7"}
    )

    # 检查 warning 被调用两次
    assert mock_logger.warning.call_count == 2
    calls = [str(call) for call in mock_logger.warning.call_args_list]
    assert any("temperature value < 1e-5" in call for call in calls)
    assert any("top_p value < 1e-5" in call for call in calls)