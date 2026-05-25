import csv
import os
import re
import requests
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from db.rds.daily_stats_db_operation import batch_save_daily_stats, cleanup_old_daily_stats
from utils.logger import logger
from utils.globals import global_config_origin
from utils.http_convert import add_http_prefix


@dataclass
class RawStatsRecord:
    app_id: str = ""
    user_scenario: str = ""
    serv_model: str = ""
    serv_worker: str = ""
    total_cnt: int = 0
    first_cost_sum: int = 0.0
    total_cost_sum: int = 0
    prompt_tokens_sum: int = 0
    completion_tokens_sum: int = 0
    total_tokens_sum: int = 0
    first_cost_max: int = 0
    first_cost_min: int = 0
    total_cost_max: int = 0
    total_cost_min: int = 0
    prompt_tokens_max: int = 0
    prompt_tokens_min: int = 0
    completion_tokens_max: int = 0
    completion_tokens_min: int = 0
    total_tokens_max: int = 0
    total_tokens_min: int = 0
    completion_throughput_avg: int = 0
    dt: int = 0
    hour: str = ""
    cluster: str = ""


@dataclass
class AggregatedStats:
    app_id: str
    user_scenario: str
    serv_model: str
    serv_worker: str
    prompt_tokens_len: float
    output_tokens_len: float
    dt: int
    extra: Dict[str, Any] = field(default_factory=dict)


class DailyStatsProcessor:
    # 文件表头
    COLUMN_NAMES = [
        'app_id', 'user_scenario', 'serv_model', 'serv_worker',
        'total_cnt', 'first_cost_sum', 'total_cost_sum',
        'prompt_tokens_sum', 'completion_tokens_sum', 'total_tokens_sum',
        'first_cost_max', 'first_cost_min', 'total_cost_max', 'total_cost_min',
        'prompt_tokens_max', 'prompt_tokens_min',
        'completion_tokens_max', 'completion_tokens_min',
        'total_tokens_max', 'total_tokens_min',
        'completion_throughput_avg', 'dt', 'hour', 'cluster'
    ]
    
    def __init__(self, source: Dict[str, Any] = None):
        self.source_config = source
        self.source_name = source.get('name') if source else None
        self.table_name = source.get('table_name') if source else None
        self.tasks = source.get('tasks', []) if source else []
        self.download_dir = os.path.join(os.getcwd(), "daily_stats")
        self.downloaded_files: List[str] = []
        self.raw_records: List[RawStatsRecord] = []
        self.aggregated_stats: List[AggregatedStats] = []
    
    def download_all_data_files(self, date_str: str = None) -> List[str]:
        """
        如果传入date_str则下载指定日期的数据，否则下载昨天的数据
        """
        if not self.source_config:
            logger.error(f"数据源配置不存在: {self.source_name}")
            return []
        
        if not date_str:
            yesterday = datetime.now() - timedelta(days=1)
            date_str = yesterday.strftime('%Y%m%d')
        
        downloaded_files = []
        
        for task in self.tasks:
            task_name = task.get('name')
            download_task_id = task.get('download_task_id')
            download_base_url = add_http_prefix(task.get('download_base_url'))
            download_token = task.get('download_token')
            
            download_url = f"{download_base_url}/{download_task_id}/{date_str}/{download_task_id}"
            
            headers = {
                'Token': download_token
            }
            
            local_filename = f"{task_name}"
            os.makedirs(self.download_dir, exist_ok=True)
            local_filepath = os.path.join(self.download_dir, local_filename)
            
            try:
                response = requests.get(download_url, headers=headers, stream=True, allow_redirects=True)
                response.raise_for_status()
                
                with open(local_filepath, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                
                downloaded_files.append(local_filepath)
                
            except requests.exceptions.RequestException as e:
                logger.error(f"下载数据源[{self.source_name}]任务[{task_name}]数据文件失败: {str(e)}")
                return []
            except IOError as e:
                logger.error(f"保存数据源[{self.source_name}]任务[{task_name}]数据文件失败: {str(e)}")
                return []
        
        self.downloaded_files = downloaded_files
        return downloaded_files
    
    def read_all_csv_files(self) -> List[RawStatsRecord]:
        if not self.downloaded_files:
            logger.error(f"数据源[{self.source_name}]没有已下载的数据文件")
            return []
        
        all_records = []
        
        for file_path in self.downloaded_files:
            if not os.path.exists(file_path):
                logger.error(f"数据源[{self.source_name}]数据文件不存在: {file_path}")
                return []
            
            file_records = self._read_single_csv(file_path)
            if not file_records:
                return []
            all_records.extend(file_records)
        
        self.raw_records = all_records
        return all_records
    
    def _read_single_csv(self, csv_file_path: str) -> List[RawStatsRecord]:
        records = []
        try:
            # 临时增加CSV字段大小限制以处理大字段
            old_limit = csv.field_size_limit()
            csv.field_size_limit(max(old_limit, 1024 * 1024 * 2))  # 设置为2MB

            with open(csv_file_path, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f, fieldnames=self.COLUMN_NAMES, delimiter='\t')
                for row in reader:
                    is_valid, err_msg = self._validate_row(row, csv_file_path)
                    if not is_valid:
                        continue
                    
                    record = RawStatsRecord(
                        app_id=row.get('app_id', ''),
                        user_scenario=row.get('user_scenario', ''),
                        serv_model=row.get('serv_model', ''),
                        serv_worker=self._extract_worker_name(row.get('serv_worker', '')),
                        total_cnt=int(row.get('total_cnt', 0)),
                        first_cost_sum=int(row.get('first_cost_sum', 0)),
                        total_cost_sum=int(row.get('total_cost_sum', 0)),
                        prompt_tokens_sum=int(row.get('prompt_tokens_sum', 0)),
                        completion_tokens_sum=int(row.get('completion_tokens_sum', 0)),
                        total_tokens_sum=int(row.get('total_tokens_sum', 0)),
                        first_cost_max=int(row.get('first_cost_max', 0)),
                        first_cost_min=int(row.get('first_cost_min', 0)),
                        total_cost_max=int(row.get('total_cost_max', 0)),
                        total_cost_min=int(row.get('total_cost_min', 0)),
                        prompt_tokens_max=int(row.get('prompt_tokens_max', 0)),
                        prompt_tokens_min=int(row.get('prompt_tokens_min', 0)),
                        completion_tokens_max=int(row.get('completion_tokens_max', 0)),
                        completion_tokens_min=int(row.get('completion_tokens_min', 0)),
                        total_tokens_max=int(row.get('total_tokens_max', 0)),
                        total_tokens_min=int(row.get('total_tokens_min', 0)),
                        completion_throughput_avg=int(row.get('completion_throughput_avg', 0)),
                        dt=int(row.get('dt', 0)),
                        hour=row.get('hour', ''),
                        cluster=row.get('cluster', '')
                    )
                    records.append(record)
            # 恢复字段大小限制
            csv.field_size_limit(old_limit)
            return records
            
        except Exception as e:
            logger.error(f"数据源[{self.source_name}]读取CSV文件[{csv_file_path}]失败: {str(e)}")
            return []
    
    def aggregate_data(self) -> List[AggregatedStats]:
        """
        对原始数据分组进行聚合计算
        """
        if not self.raw_records:
            logger.error(f"数据源[{self.source_name}]没有原始数据可供聚合")
            return []
        
        # 按分组键进行聚合
        grouped_data: Dict[tuple, List[RawStatsRecord]] = {}
        for record in self.raw_records:
            group_key = (
                record.app_id,
                record.user_scenario,
                record.serv_model,
                record.serv_worker
            )
            
            if group_key not in grouped_data:
                grouped_data[group_key] = []
            grouped_data[group_key].append(record)
        
        # 对每个分组进行聚合计算
        aggregated_results = []
        for group_key, records in grouped_data.items():
            aggregated = self._calculate_aggregation(group_key, records)
            if aggregated:
                aggregated_results.append(aggregated)
        
        self.aggregated_stats = aggregated_results
        return aggregated_results
    
    def _calculate_aggregation(self, group_key: tuple, records: List[RawStatsRecord]) -> Optional[AggregatedStats]:
        if not records:
            return None
        
        app_id, user_scenario, serv_model, serv_worker = group_key
        
        total_requests = sum(r.total_cnt for r in records)
        
        if total_requests == 0:
            return None
        
        # 计算平均输入token长度：prompt_tokens_sum / total_cnt
        total_prompt_tokens = sum(r.prompt_tokens_sum for r in records)
        prompt_tokens_avg = total_prompt_tokens / total_requests
        
        # 计算平均输出token长度：completion_tokens_sum / total_cnt
        total_completion_tokens = sum(r.completion_tokens_sum for r in records)
        output_tokens_avg = total_completion_tokens / total_requests
        
        # 提取第一条记录的dt
        dt = records[0].dt

        # 提取第一条记录的cluster
        cluster = records[0].cluster
        
        extra = {
            'total_requests': total_requests,
            'cluster': cluster,
        }
        
        return AggregatedStats(
            app_id=app_id,
            user_scenario=user_scenario,
            serv_model=serv_model,
            serv_worker=serv_worker,
            prompt_tokens_len=prompt_tokens_avg,
            output_tokens_len=output_tokens_avg,
            dt=dt,
            extra=extra
        )
    
    def save_to_database(self) -> int:
        if not self.aggregated_stats:
            logger.error(f"数据源[{self.source_name}]没有聚合数据可供保存")
            return 0
        
        db_records = []
        for stat in self.aggregated_stats:
            db_records.append({
                'app_id': stat.app_id,
                'user_scenario': stat.user_scenario,
                'serv_model': stat.serv_model,
                'serv_worker': stat.serv_worker,
                'prompt_tokens_len': stat.prompt_tokens_len,
                'output_tokens_len': stat.output_tokens_len,
                'dt': stat.dt,
                'extra': stat.extra
            })
        
        try:
            success = batch_save_daily_stats(self.source_name, db_records)
            if not success:
                logger.error(f"数据源[{self.source_name}]保存数据到数据库失败")
            return len(db_records)
        except Exception as e:
            logger.error(f"数据源[{self.source_name}]保存数据到数据库时发生异常: {str(e)}")
            return 0
    
    def delete_old_data(self) -> bool:
        try:
            success = cleanup_old_daily_stats(self.source_name, 180)
            if not success:
                logger.error(f"数据源[{self.source_name}]删除半年前的数据失败")
            return success
        except Exception as e:
            logger.error(f"数据源[{self.source_name}]删除半年前的数据时发生异常: {str(e)}")
            return False

    def process(self, date_str: str = None) -> int:
        downloaded_files = self.download_all_data_files(date_str)
        if not downloaded_files:
            return 0
        
        records = self.read_all_csv_files()
        if not records:
            return 0
        
        aggregated = self.aggregate_data()
        if not aggregated:
            return 0
        
        db_len = self.save_to_database()
        if not db_len:
            return 0

        self.delete_old_data()
        
        logger.info(f"数据源[{self.source_name}]处理完成, 数据条数: {db_len}")
        return db_len
    
    @staticmethod
    def _extract_worker_name(serv_worker: str) -> str:
        """
        从 serv_worker URL 中提取 worker 名称
        """
        if not serv_worker:
            return serv_worker
        http_prefix = add_http_prefix('')
        match = re.search(rf'{http_prefix}(.+?)-proxy', serv_worker)
        if match:
            return match.group(1)
        
        return serv_worker
    
    def _validate_row(self, row: Dict[str, Any], csv_file_path: str) -> tuple:
        def is_invalid(value):
            if value is None:
                return True
            return value.lower() == 'null' or value.strip() == '' or value.lower() == 'unknown'
        
        def can_convert_to_int(value):
            if value is None:
                return False
            try:
                int(value)
                return True
            except (ValueError, TypeError):
                return False
        
        # zrole和zlm校验条件不一样
        filename = os.path.basename(csv_file_path).lower()

        # 检查必填字段是否有效
        if is_invalid(row.get('app_id')) or is_invalid(row.get('user_scenario')) or is_invalid(row.get('serv_model')) or is_invalid(row.get('serv_worker')):
            return False, f"跳过无效行: app_id={row.get('app_id')}, user_scenario={row.get('user_scenario')}, serv_model={row.get('serv_model')}, serv_worker={row.get('serv_worker')}"
        
        # 检查app_id长度，太长的是无效的（限制50字符）
        app_id_value = row.get('app_id', '')
        if len(app_id_value) > 50:
            return False, f"跳过无效行: app_id长度超过限制({len(app_id_value)} > 50), app_id={app_id_value}"
        
        # 检查user_scenario长度，太长的是无效的（限制10字符）
        user_scenario_value = row.get('user_scenario', '')
        max_length = 50 if filename == 'zlm' else 10
        if len(user_scenario_value) > max_length:
            return False, f"跳过无效行: user_scenario长度超过限制({len(user_scenario_value)} > {max_length}), user_scenario={user_scenario_value}"
        
        # 检查serv_model长度，太长的是无效的（限制50字符）
        serv_model_value = row.get('serv_model', '')
        if len(serv_model_value) > 50:
            return False, f"跳过无效行: serv_model长度超过限制({len(serv_model_value)} > 50), serv_model={serv_model_value}"
        
        # 检查serv_worker长度，太长的是无效的（限制100字符）
        serv_worker_value = row.get('serv_worker', '')
        if len(serv_worker_value) > 100:
            return False, f"跳过无效行: serv_worker长度超过限制({len(serv_worker_value)} > 100), serv_worker={serv_worker_value}"
        
        # 检查数值字段是否可以转换为int
        for field in self.COLUMN_NAMES[4:-2]:
            if not can_convert_to_int(row.get(field)):
                return False, f"跳过无效行: {field}无法转换为int({row.get(field)}), app_id={app_id_value}"
        
        # 检查total_cnt，小于100的是无效的
        total_cnt_value = int(row.get('total_cnt', 0))
        if filename != "zlm" and total_cnt_value < 100:
            return False, f"跳过无效行: total_cnt小于100({total_cnt_value}), app_id={app_id_value}"

        return True, ""


def process_all_daily_stats(source_names: List[str] = None, date_str: str = None) -> Dict[str, int]:
    """
    source_names：如果为 None，则处理所有数据源；如果指定了列表，则只处理列表中的数据源（用于重试）。
    date_str：如果不为None，则下载指定日期的数据，否则下载昨天的数据，用于手动下载
    """
    config = global_config_origin.daily_stats_sources
    results = {}
    
    for source in config.get('sources', []):
        source_name = source.get('name')
        if not source_name:
            continue
        
        # 如果指定了数据源列表，则只处理列表中的数据源
        if source_names and source_name not in source_names:
            logger.info(f"跳过数据源[{source_name}]，不在待处理列表中")
            continue
        
        try:
            processor = DailyStatsProcessor(source=source)
            db_len = processor.process(date_str)
            results[source_name] = db_len
            if not db_len:
                logger.error(f"数据源[{source_name}]处理失败")
        except Exception as e:
            logger.error(f"处理数据源[{source_name}]时发生异常: {str(e)}")
            results[source_name] = 0
    
    # 记录失败的数据源
    failed_sources = [k for k, v in results.items() if not v]
    if failed_sources:
        logger.error(f"失败的数据源列表: {failed_sources}")
    
    return results

