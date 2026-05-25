import sys
import os
import logging
import pytest
from unittest.mock import patch

# 添加项目根目录到 Python 路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from utils.consistent_hash_router import ConsistentHashRouter

# 配置日志记录器
logging.basicConfig(level=logging.DEBUG, format='%(name)s - %(levelname)s - %(message)s')


@pytest.fixture
def clear_cache():
    """清除缓存，确保测试之间互不影响"""
    ConsistentHashRouter._intervals_cache = {}
    ConsistentHashRouter._cache_expiry = {}
    yield
    # 测试后再次清除
    ConsistentHashRouter._intervals_cache = {}
    ConsistentHashRouter._cache_expiry = {}


def test_select_by_percentage_empty_workers(clear_cache):
    """测试当 workers_with_pct 为空时的行为"""
    worker, interval = ConsistentHashRouter.select_by_percentage("test_session", [])
    assert worker is None
    assert interval == {}


def test_select_by_percentage_single_worker(clear_cache):
    """测试只有一个 worker 时的行为"""
    workers = [{"worker": "worker1", "pct": 100}]
    worker, interval = ConsistentHashRouter.select_by_percentage("test_session", workers)
    assert worker == "worker1"
    assert interval["worker"] == "worker1"
    assert interval["pct"] == 100

def test_select_by_percentage_multiple_workers(clear_cache):
    """测试多个 worker 时的行为"""
    workers = [
        {"worker": "worker1", "pct": 30},
        {"worker": "worker2", "pct": 30},
        {"worker": "worker3", "pct": 40}
    ]

    # 测试多个会话 ID，确保分配符合百分比
    results = {}
    for i in range(10000):
        session_id = f"session_{i}"
        worker, _ = ConsistentHashRouter.select_by_percentage(session_id, workers)
        results[worker] = results.get(worker, 0) + 1

    # 验证分配比例是否接近预期（允许 5% 的误差）
    total = sum(results.values())
    assert abs(results.get("worker1", 0) / total - 0.3) < 0.01
    assert abs(results.get("worker2", 0) / total - 0.3) < 0.01
    assert abs(results.get("worker3", 0) / total - 0.4) < 0.01

def test_select_by_percentage_same_session_id(clear_cache):
    """测试相同会话 ID 总是路由到相同的 worker"""
    workers = [
        {"worker": "worker1", "pct": 30},
        {"worker": "worker2", "pct": 30},
        {"worker": "worker3", "pct": 40}
    ]

    # 多次调用，确保相同会话 ID 总是返回相同的 worker
    session_id = "fixed_session"
    worker1, _ = ConsistentHashRouter.select_by_percentage(session_id, workers)

    for _ in range(10):
        worker2, _ = ConsistentHashRouter.select_by_percentage(session_id, workers)
        assert worker1 == worker2

@pytest.mark.parametrize("workers,total_pct", [
    # 百分比总和小于 100%
    ([
        {"worker": "worker1", "pct": 30},
        {"worker": "worker2", "pct": 30},
        {"worker": "worker3", "pct": 30}
    ], 90),
    # 百分比总和大于 100%
    ([
        {"worker": "worker1", "pct": 40},
        {"worker": "worker2", "pct": 40},
        {"worker": "worker3", "pct": 40}
    ], 120)
])
def test_select_by_percentage_invalid_percentages(clear_cache, mocker, workers, total_pct):
    """测试百分比总和不为 100% 时的行为"""
    # 使用 pytest-mock 提供的 mocker 替代 patch
    mock_logger = mocker.patch('utils.consistent_hash_router.logger')

    worker, _ = ConsistentHashRouter.select_by_percentage("test_session", workers)

    # 验证是否调用了warning方法
    mock_logger.warning.assert_called_once()

    # 验证调用参数中是否包含预期的消息
    call_args = mock_logger.warning.call_args[0][0]
    assert "百分比之和不为100%" in call_args

    # 验证是否显示了正确的百分比值
    assert str(total_pct) in call_args

@pytest.mark.parametrize("session_id", [
    "",  # 空字符串
    None  # None值
])
def test_select_by_percentage_empty_session_id(clear_cache, session_id):
    """测试会话 ID 为空时的行为"""
    workers = [{"worker": "worker1", "pct": 100}]

    worker, _ = ConsistentHashRouter.select_by_percentage(session_id, workers)
    assert worker == "worker1"

@pytest.mark.parametrize("hash_value,expected_worker,interval_desc", [
    (150000, "worker1", "0-300000"),  # 第一个区间
    (450000, "worker2", "300000-600000"),  # 第二个区间
    (800000, "worker3", "600000-1000000")  # 第三个区间
])
def test_select_by_percentage_hash_distribution(clear_cache, mocker, hash_value, expected_worker, interval_desc):
    """测试哈希值在区间内的分布"""
    # 使用 pytest-mock 提供的 mocker 替代 patch
    mock_calculate_hash = mocker.patch('utils.consistent_hash_router.ConsistentHashRouter.calculate_hash')
    mock_calculate_hash.return_value = hash_value

    workers = [
        {"worker": "worker1", "pct": 30},
        {"worker": "worker2", "pct": 30},
        {"worker": "worker3", "pct": 40}
    ]

    worker, interval = ConsistentHashRouter.select_by_percentage("test_session", workers)
    assert worker == expected_worker

@pytest.mark.parametrize("hash_value,expected_worker,boundary_desc", [
    (0, "worker1", "boundary_start"),
    (500000, "worker2", "boundary_end/boundary_start"),
    (1000001, "worker1", "boundary_end")
])
def test_select_by_percentage_boundary_cases(clear_cache, mocker, hash_value, expected_worker, boundary_desc):
    """测试边界情况处理"""
    mock_hash = mocker.patch('utils.consistent_hash_router.ConsistentHashRouter.calculate_hash')
    mock_hash.return_value = hash_value

    workers = [
        {"worker": "worker1", "pct": 50},
        {"worker": "worker2", "pct": 50}
    ]

    worker, _ = ConsistentHashRouter.select_by_percentage("test_session", workers)
    assert worker == expected_worker

def test_select_by_percentage_fast_hash_vs_md5(clear_cache):
    """测试快速哈希和 MD5 哈希的行为差异"""
    workers = [
        {"worker": "worker1", "pct": 50},
        {"worker": "worker2", "pct": 50}
    ]

    # 使用快速哈希
    worker_fast, _ = ConsistentHashRouter.select_by_percentage(
        "test_session", workers, use_fast_hash=True
    )

    # 使用 MD5 哈希
    worker_md5, _ = ConsistentHashRouter.select_by_percentage(
        "test_session", workers, use_fast_hash=False
    )

    # 注意：两种哈希算法可能会将相同的会话 ID 哈希到相同的区间
    # 但这个测试可以验证两种哈希算法都能正常工作
    assert worker_fast in ["worker1", "worker2"]
    assert worker_md5 in ["worker1", "worker2"]


def test_select_by_percentage_decimal_percentages(clear_cache):
    """测试百分比为小数值时的行为"""
    workers = [
        {"worker": "worker1", "pct": 45.5},
        {"worker": "worker2", "pct": 54.5}
    ]

    # 测试多个会话 ID，确保分配符合百分比
    results = {}
    for i in range(10000):
        session_id = f"session_{i}"
        worker, _ = ConsistentHashRouter.select_by_percentage(session_id, workers)
        results[worker] = results.get(worker, 0) + 1

    # 验证分配比例是否接近预期（允许 1% 的误差）
    total = sum(results.values())
    assert abs(results.get("worker1", 0) / total - 0.455) < 0.01
    assert abs(results.get("worker2", 0) / total - 0.545) < 0.01
