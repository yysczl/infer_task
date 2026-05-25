from fastchat.serve.utils import truncate_long_base64_url, validate_and_parse_lora_config
import pytest
import tempfile
import os


def test_truncate_base64_url_long_payload():
    prefix = "data:image/png;base64,"
    payload = "a" * 200
    truncated = truncate_long_base64_url(prefix + payload, max_length=50)
    assert truncated == prefix + payload[:50]


def test_truncate_base64_url_short_payload_no_change():
    prefix = "data:image/png;base64,"
    payload = "abc123"
    original = prefix + payload
    assert truncate_long_base64_url(original, max_length=50) == original


def test_truncate_base64_url_non_data_uri():
    url = "http://example.com/image.png"
    assert truncate_long_base64_url(url, max_length=10) == url


def test_truncate_base64_url_case_insensitive_prefix():
    prefix = "DATA:IMAGE/JPEG;BASE64,"
    payload = "b" * 80
    truncated = truncate_long_base64_url(prefix + payload, max_length=10)
    assert truncated == prefix + payload[:10]


# Tests for validate_and_parse_lora_config
def test_validate_and_parse_lora_config_single_adapter():
    """测试单个 adapter 的正常情况"""
    with tempfile.TemporaryDirectory() as tmpdir:
        lora_path = os.path.join(tmpdir, "lora1")
        os.makedirs(lora_path)
        result = validate_and_parse_lora_config("lora1", lora_path, "base_model")
        assert result.adapters_dict_for_vllm_worker == {"lora1": (1, lora_path)}
        assert len(result.lora_modules_for_vllm_serve) == 1
        assert result.lora_modules_for_vllm_serve[0].name == "lora1"
        assert result.lora_modules_for_vllm_serve[0].path == lora_path
        assert result.lora_modules_for_vllm_serve[0].base_model_name == "base_model"


def test_validate_and_parse_lora_config_multiple_adapters():
    """测试多个 adapters 的正常情况"""
    with tempfile.TemporaryDirectory() as tmpdir:
        lora_path1 = os.path.join(tmpdir, "lora1")
        lora_path2 = os.path.join(tmpdir, "lora2")
        lora_path3 = os.path.join(tmpdir, "lora3")
        os.makedirs(lora_path1)
        os.makedirs(lora_path2)
        os.makedirs(lora_path3)
        
        result = validate_and_parse_lora_config(
            "lora1,lora2,lora3", 
            f"{lora_path1},{lora_path2},{lora_path3}", 
            "base_model"
        )
        adapters_dict = result.adapters_dict_for_vllm_worker
        assert len(adapters_dict) == 3
        assert adapters_dict["lora1"] == (1, lora_path1)
        assert adapters_dict["lora2"] == (2, lora_path2)
        assert adapters_dict["lora3"] == (3, lora_path3)
        
        lora_modules = result.lora_modules_for_vllm_serve
        assert len(lora_modules) == 3
        assert lora_modules[0].name == "lora1"
        assert lora_modules[0].path == lora_path1
        assert lora_modules[1].name == "lora2"
        assert lora_modules[1].path == lora_path2
        assert lora_modules[2].name == "lora3"
        assert lora_modules[2].path == lora_path3


def test_validate_and_parse_lora_config_none_input():
    """测试输入为 None 的情况（应该抛出 ValueError）"""
    with pytest.raises(ValueError, match="cannot be empty"):
        validate_and_parse_lora_config(None, "/path1", "base_model")
    
    with pytest.raises(ValueError, match="cannot be empty"):
        validate_and_parse_lora_config("lora1", None, "base_model")
    
    with pytest.raises(ValueError, match="cannot be empty"):
        validate_and_parse_lora_config(None, None, "base_model")
    
    with pytest.raises(ValueError, match="cannot be empty"):
        validate_and_parse_lora_config("lora1", "/path1", None)


def test_validate_and_parse_lora_config_empty_string():
    """测试输入为空字符串的情况"""
    with pytest.raises(ValueError, match="cannot be empty"):
        validate_and_parse_lora_config("", "/path1", "base_model")
    
    with pytest.raises(ValueError, match="cannot be empty"):
        validate_and_parse_lora_config("lora1", "", "base_model")
    
    with pytest.raises(ValueError, match="cannot be empty"):
        validate_and_parse_lora_config("", "", "base_model")


def test_validate_and_parse_lora_config_length_mismatch():
    """测试 adapter_names 和 lora_paths 长度不一致的情况"""
    with tempfile.TemporaryDirectory() as tmpdir:
        lora_path1 = os.path.join(tmpdir, "lora1")
        os.makedirs(lora_path1)
        
        with pytest.raises(ValueError, match="must have the same number of elements"):
            validate_and_parse_lora_config("lora1,lora2", lora_path1, "base_model")
        
        with pytest.raises(ValueError, match="must have the same number of elements"):
            validate_and_parse_lora_config("lora1", f"{lora_path1},{lora_path1}", "base_model")


def test_validate_and_parse_lora_config_empty_after_split():
    """测试分割后为空列表的情况（只有逗号，会抛出 ValueError）"""
    with pytest.raises(ValueError, match="cannot be empty"):
        validate_and_parse_lora_config(",", ",", "base_model")


def test_validate_and_parse_lora_config_empty_adapter_name():
    """测试 adapter_name 中包含空字符串的情况（空字符串被过滤后导致长度不匹配）"""
    with tempfile.TemporaryDirectory() as tmpdir:
        lora_path1 = os.path.join(tmpdir, "lora1")
        lora_path2 = os.path.join(tmpdir, "lora2")
        os.makedirs(lora_path1)
        os.makedirs(lora_path2)
        
        with pytest.raises(ValueError, match="must have the same number of elements"):
            validate_and_parse_lora_config(",lora2", f"{lora_path1},{lora_path2}", "base_model")
        
        with pytest.raises(ValueError, match="must have the same number of elements"):
            validate_and_parse_lora_config("lora1,", f"{lora_path1},{lora_path2}", "base_model")


def test_validate_and_parse_lora_config_empty_lora_path():
    """测试 lora_path 中包含空字符串的情况（空字符串被过滤后导致长度不匹配）"""
    with tempfile.TemporaryDirectory() as tmpdir:
        lora_path1 = os.path.join(tmpdir, "lora1")
        lora_path2 = os.path.join(tmpdir, "lora2")
        os.makedirs(lora_path1)
        os.makedirs(lora_path2)
        
        with pytest.raises(ValueError, match="must have the same number of elements"):
            validate_and_parse_lora_config("lora1,lora2", f",{lora_path2}", "base_model")
        
        with pytest.raises(ValueError, match="must have the same number of elements"):
            validate_and_parse_lora_config("lora1,lora2", f"{lora_path1},", "base_model")


def test_validate_and_parse_lora_config_with_spaces():
    """测试输入带空格的情况（应该被 trim）"""
    with tempfile.TemporaryDirectory() as tmpdir:
        lora_path1 = os.path.join(tmpdir, "lora1")
        lora_path2 = os.path.join(tmpdir, "lora2")
        os.makedirs(lora_path1)
        os.makedirs(lora_path2)
        
        result = validate_and_parse_lora_config(
            " lora1 , lora2 ", 
            f" {lora_path1} , {lora_path2} ", 
            "base_model"
        )
        adapters_dict = result.adapters_dict_for_vllm_worker
        assert "lora1" in adapters_dict
        assert "lora2" in adapters_dict
        assert adapters_dict["lora1"] == (1, lora_path1)
        assert adapters_dict["lora2"] == (2, lora_path2)


def test_validate_and_parse_lora_config_path_not_exists():
    """测试路径不存在的情况"""
    with pytest.raises(ValueError, match="lora_path does not exist"):
        validate_and_parse_lora_config("lora1", "/nonexistent/path", "base_model")


def test_validate_and_parse_lora_config_adapter_id_starts_from_one():
    """测试 adapter_id 从 1 开始递增"""
    with tempfile.TemporaryDirectory() as tmpdir:
        lora_path1 = os.path.join(tmpdir, "lora1")
        lora_path2 = os.path.join(tmpdir, "lora2")
        lora_path3 = os.path.join(tmpdir, "lora3")
        os.makedirs(lora_path1)
        os.makedirs(lora_path2)
        os.makedirs(lora_path3)
        
        result = validate_and_parse_lora_config(
            "lora1,lora2,lora3", 
            f"{lora_path1},{lora_path2},{lora_path3}", 
            "base_model"
        )
        adapters_dict = result.adapters_dict_for_vllm_worker
        assert adapters_dict["lora1"][0] == 1
        assert adapters_dict["lora2"][0] == 2
        assert adapters_dict["lora3"][0] == 3


def test_validate_and_parse_lora_config_served_model_empty():
    """测试 served_model 为空字符串的情况"""
    with tempfile.TemporaryDirectory() as tmpdir:
        lora_path = os.path.join(tmpdir, "lora1")
        os.makedirs(lora_path)
        
        with pytest.raises(ValueError, match="cannot be empty"):
            validate_and_parse_lora_config("lora1", lora_path, "")