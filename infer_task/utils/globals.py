import multiprocessing
from utils.file import read_json_file

class GlobalConfig:
    _instance = None

    def __new__(cls):
        if not cls._instance:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if not self._initialized:
            # 初始化操作
            self._init_config()
            self._initialized = True

    def _init_config(self):
        self.default_benchmark_config = self._load_config_file('/home/homework/global_conf/default_benchmark.json')
        self.default_vllm_worker_config = self._load_config_file('/home/homework/global_conf/default_vllm_worker.json')
        self.default_service_config = self._load_config_file('/home/homework/global_conf/default_service_config.json')
        self.default_eval_config = self._load_config_file('/home/homework/global_conf/default_eval.json')
        self.resources = self._load_config_file('/home/homework/global_conf/basic_resources.json')
        self.worker_model_relation = self._load_config_file('/home/homework/global_conf/worker_model_relation.json')
        self.daily_stats_sources = self._load_config_file('/home/homework/global_conf/daily_stats_sources.json')
        
        #本地job运行时记录，无需长期保存
        self.job_process_dict = {}
        # 初始化多进程管理器，后续可能迁移到数据库中进行
        self.manager = multiprocessing.Manager()
        self.mpcomm_shared = self.manager.dict()

    @staticmethod
    def _load_config_file(file_path: str) -> dict:
        """带异常处理的配置文件加载"""
        config = read_json_file(file_path)
        if config is None:
            raise ValueError(f"配置文件 {file_path} 加载失败，请检查路径或格式")
        return config

# 单例实例化（模块级单例）
global_config_origin = GlobalConfig()
