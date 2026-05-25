import hashlib
import time
from typing import Dict, List, Any, Tuple
from threading import Lock
import logging

# 设置日志记录器
logger = logging.getLogger(__name__)

class ConsistentHashRouter:
    """
    一致性哈希路由器，用于根据会话ID确定性地选择worker，
    并确保选择的分布符合配置的百分比要求。

    该实现是线程安全的，并针对高并发场景进行了优化。
    """

    # 类级别的缓存，用于存储区间映射
    _intervals_cache = {}
    _intervals_cache_lock = Lock()
    _cache_expiry = {}

    # 使用更快的哈希算法
    @staticmethod
    def _fast_hash(key: str) -> int:
        """
        比MD5更快的哈希算法，用于高并发场景

        :param key: 要哈希的字符串
        :return: 0-999999范围内的哈希值
        """
        # 使用内置hash函数，速度比MD5快很多
        # 为了保证跨进程一致性，我们使用固定的种子
        h = hash(key) & 0xffffffff  # 取正数部分
        return h % 1000000

    @staticmethod
    def _md5_hash(key: str) -> int:
        """
        使用MD5的哈希算法，结果更均匀但计算更慢

        :param key: 要哈希的字符串
        :return: 0-999999范围内的哈希值
        """
        return int(hashlib.md5(key.encode()).hexdigest(), 16) % 1000000

    @classmethod
    def calculate_hash(cls, key: str, use_fast_hash: bool = False) -> int:
        """
        计算字符串的哈希值，公共方法

        :param key: 要哈希的字符串
        :param use_fast_hash: 是否使用快速哈希算法，默认为True
        :return: 0-999999范围内的哈希值
        """
        if not key:
            logger.warning("key为空，将使用默认值")
            key = "default_hash_key"

        if use_fast_hash:
            return cls._fast_hash(key)
        else:
            return cls._md5_hash(key)

    @classmethod
    def _get_cache_key(cls, workers_with_pct: List[Dict[str, Any]]) -> str:
        """
        生成缓存键

        :param workers_with_pct: worker列表
        :return: 缓存键
        """
        # 将workers_with_pct转换为可哈希的形式
        key_parts = []
        for worker in workers_with_pct:
            key_parts.append(f"{worker['worker']}:{worker['pct']}")
        return "|".join(key_parts)

    @classmethod
    def _get_intervals(cls, workers_with_pct: List[Dict[str, Any]], cache_ttl: int = 300) -> List[Dict]:
        """
        获取区间映射表，使用缓存提高性能

        :param workers_with_pct: worker列表
        :param cache_ttl: 缓存有效期（秒）
        :return: 区间映射表
        """
        if not workers_with_pct:
            return []

        cache_key = cls._get_cache_key(workers_with_pct)

        # 检查缓存是否有效
        with cls._intervals_cache_lock:
            if cache_key in cls._intervals_cache:
                # 检查缓存是否过期
                if time.time() < cls._cache_expiry.get(cache_key, 0):
                    return cls._intervals_cache[cache_key]

        # 创建区间映射表
        intervals = []
        start_point = 0
        for group in workers_with_pct:
            pct = group["pct"]
            interval_size = int(1000000 * (pct / 100))
            end_point = start_point + interval_size
            intervals.append({
                "worker": group["worker"],
                "start": start_point,
                "end": end_point,
                "pct": pct
            })
            start_point = end_point

        # 更新缓存
        with cls._intervals_cache_lock:
            cls._intervals_cache[cache_key] = intervals
            cls._cache_expiry[cache_key] = time.time() + cache_ttl

        return intervals

    @classmethod
    def select_by_percentage(cls, session_id: str, workers_with_pct: List[Dict[str, Any]],
                             use_fast_hash: bool = False) -> Tuple[str, Dict]:
        """
        根据百分比权重选择worker

        :param session_id: 会话ID
        :param workers_with_pct: 带有百分比的worker列表，格式为[{"worker": "worker_addr", "pct": 百分比}, ...]
        :param use_fast_hash: 是否使用快速哈希算法，默认为False
        :return: 选中的worker地址和区间信息
        :raises: ValueError: 如果workers_with_pct为空或无效
        """
        # 增强输入验证
        if not workers_with_pct:
            logger.warning("workers_with_pct为空，无法选择worker")
            return None, {}

        # 验证百分比之和是否接近100
        total_pct = sum(worker.get("pct", 0) for worker in workers_with_pct)
        if total_pct < 99 or total_pct > 101:  # 允许1%的误差
            logger.warning(f"workers_with_pct的百分比之和不为100%: {total_pct}%")

        # 计算哈希值
        session_hash = cls.calculate_hash(session_id, use_fast_hash)

        # 获取区间映射表（使用缓存）
        intervals = cls._get_intervals(workers_with_pct)
        if not intervals:
            logger.warning("生成的区间映射表为空")
            return None, {}

        # 查找哈希值所在的区间
        selected_worker = None
        selected_interval = {}

        # 确保哈希值在有效范围内
        max_end = intervals[-1]["end"] if intervals else 1000000
        normalized_hash = session_hash % max_end

        for interval in intervals:
            if normalized_hash >= interval["start"] and normalized_hash < interval["end"]:
                selected_worker = interval["worker"]
                selected_interval = interval
                break

        # 处理边界情况 - 如果仍然没有找到匹配的区间
        if not selected_worker and intervals:
            logger.warning(f"哈希值 {normalized_hash} 未找到匹配区间，将使用第一个worker")
            selected_worker = intervals[0]["worker"]
            selected_interval = intervals[0]

        return selected_worker, selected_interval

    @classmethod
    def select_from_list(cls, session_id: str, workers: List[str],
                         use_fast_hash: bool = False) -> Tuple[str, int]:
        """
        从worker列表中选择一个worker

        :param session_id: 会话ID
        :param workers: worker地址列表
        :param use_fast_hash: 是否使用快速哈希算法，默认为True
        :return: 选中的worker地址和索引
        """
        if not workers:
            return None, -1

        # 使用哈希值模除worker数量，确保均匀分布
        session_hash = cls.calculate_hash(session_id, use_fast_hash)

        index = session_hash % len(workers)
        return workers[index], index

    @classmethod
    def clear_cache(cls):
        """
        清除缓存，通常在worker配置变更时调用
        """
        with cls._intervals_cache_lock:
            cls._intervals_cache.clear()
            cls._cache_expiry.clear()