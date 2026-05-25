from db.rds.mysql.busi_session import session_instance
from typing import Optional, List, Dict, Any
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError
import json
from utils.logger import logger
from utils.globals import global_config_origin
from datetime import datetime, timedelta


# 数据源到表名的映射
_source_table_mapping_cache: Optional[Dict[str, str]] = None

def _get_source_table_mapping() -> Dict[str, str]:
    global _source_table_mapping_cache
    if _source_table_mapping_cache is not None:
        return _source_table_mapping_cache
    
    config = global_config_origin.daily_stats_sources
    mapping = {}
    for source in config.get('sources', []):
        source_name = source.get('name')
        table_name = source.get('table_name')
        if source_name and table_name:
            mapping[source_name] = table_name
    
    _source_table_mapping_cache = mapping
    return _source_table_mapping_cache

def get_table_name(source: str) -> str:
    source_table_mapping = _get_source_table_mapping()
    if source not in source_table_mapping:
        raise ValueError(f"未知的数据源: {source}，支持的数据源: {list(source_table_mapping.keys())}")
    return source_table_mapping[source]

def batch_save_daily_stats(source: str, records: List[Dict[str, Any]]) -> bool:
    table_name = get_table_name(source)
    session = session_instance()
    try:
        session.begin()
        insert_text = f"""
        INSERT INTO {table_name} 
        (app_id, user_scenario, serv_model, serv_worker, prompt_tokens_len, output_tokens_len, dt, extra)
        VALUES 
        (:app_id, :user_scenario, :serv_model, :serv_worker, :prompt_tokens_len, :output_tokens_len, :dt, :extra)
        ON DUPLICATE KEY UPDATE
        prompt_tokens_len = VALUES(prompt_tokens_len),
        output_tokens_len = VALUES(output_tokens_len),
        extra = VALUES(extra)
        """
        
        processed_records = []
        for record in records:
            extra_json = json.dumps(record.get('extra')) if record.get('extra') else None
            processed_records.append({
                'app_id': record['app_id'],
                'user_scenario': record['user_scenario'],
                'serv_model': record['serv_model'],
                'serv_worker': record['serv_worker'],
                'prompt_tokens_len': record['prompt_tokens_len'],
                'output_tokens_len': record['output_tokens_len'],
                'dt': record['dt'],
                'extra': extra_json
            })

        session.execute(text(insert_text).execution_options(timeout=10), processed_records)
        session.commit()
        return True
    except TimeoutError as te:
        session.rollback()
        logger.error(f"批量保存{table_name}记录超时: {str(te)}")
        return False
    except Exception as e:
        session.rollback()
        logger.error(f"批量保存{table_name}记录失败: {str(e)}")
        return False
    finally:
        session.close()

def cleanup_old_daily_stats(source: str, days: int = 30) -> bool:
    table_name = get_table_name(source)
    # 计算截止日期（格式：YYYYMMDD，如20260114）
    cutoff_date = datetime.now() - timedelta(days=days)
    cutoff_time = int(cutoff_date.strftime('%Y%m%d'))
    
    delete_text = f"""
    DELETE FROM {table_name} 
    WHERE dt < :cutoff_time
    """
    session = session_instance()
    try:
        session.begin()
        result = session.execute(text(delete_text).execution_options(timeout=10), {
            'cutoff_time': cutoff_time
        })
        deleted_count = result.rowcount
        session.commit()
        return True
    except TimeoutError as te:
        session.rollback()
        logger.error(f"清理{table_name}旧记录超时: {str(te)}")
        return False
    except Exception as e:
        session.rollback()
        logger.error(f"清理{table_name}旧记录失败: {str(e)}")
        return False
    finally:
        session.close()

def get_all_app_ids(source: str) -> List[str]:
    table_name = get_table_name(source)
    query_text = f"""
    SELECT DISTINCT app_id FROM {table_name} ORDER BY app_id
    """
    session = session_instance()
    try:
        results = session.execute(text(query_text).execution_options(timeout=5), {}).fetchall()
        app_ids = [row[0] for row in results]
        return app_ids
    except TimeoutError as te:
        logger.error(f"查询{table_name} app_id列表超时: {str(te)}")
        return []
    except Exception as e:
        logger.error(f"查询{table_name} app_id列表失败: {str(e)}")
        return []
    finally:
        session.close()


def get_workers_by_app_ids(source: str, app_ids: List[str]) -> List[str]:
    if not app_ids:
        return []
    
    table_name = get_table_name(source)
    placeholders = ','.join([f':app_id_{i}' for i in range(len(app_ids))])
    query_text = f"""
    SELECT DISTINCT serv_worker FROM {table_name} 
    WHERE app_id IN ({placeholders})
    ORDER BY serv_worker
    """
    
    params = {f'app_id_{i}': app_id for i, app_id in enumerate(app_ids)}
    
    session = session_instance()
    try:
        results = session.execute(
            text(query_text).execution_options(timeout=5), 
            params
        ).fetchall()
        workers = [row[0] for row in results]
        return workers
    except TimeoutError as te:
        logger.error(f"查询{table_name} worker列表超时: {str(te)}")
        return []
    except Exception as e:
        logger.error(f"查询{table_name} worker列表失败: {str(e)}")
        return []
    finally:
        session.close()


def get_stats_for_visualization(
    source: str,
    app_ids: List[str],
    start_dt: Optional[int] = None,
    end_dt: Optional[int] = None
) -> List[Dict[str, Any]]:
    """获取用于可视化的统计数据，支持多app_id查询，自动按worker聚合
    """
    if not app_ids:
        return []
    
    table_name = get_table_name(source)
    
    # 构建 app_id IN 条件
    placeholders = ','.join([f':app_id_{i}' for i in range(len(app_ids))])
    params = {f'app_id_{i}': app_id for i, app_id in enumerate(app_ids)}
    
    # 构建日期条件
    date_conditions = []
    if start_dt:
        date_conditions.append("dt >= :start_dt")
        params['start_dt'] = start_dt
    if end_dt:
        date_conditions.append("dt <= :end_dt")
        params['end_dt'] = end_dt
    
    date_clause = " AND " + " AND ".join(date_conditions) if date_conditions else ""
    
    # 当选择多个app_id时，按serv_worker和dt聚合，计算加权平均
    query_text = f"""
    SELECT 
        serv_worker,
        dt,
        JSON_EXTRACT(extra, '$.cluster') as cluster,
        SUM(prompt_tokens_len * JSON_EXTRACT(extra, '$.total_requests')) / 
            NULLIF(SUM(JSON_EXTRACT(extra, '$.total_requests')), 0) as prompt_tokens_len,
        SUM(output_tokens_len * JSON_EXTRACT(extra, '$.total_requests')) / 
            NULLIF(SUM(JSON_EXTRACT(extra, '$.total_requests')), 0) as output_tokens_len,
        SUM(JSON_EXTRACT(extra, '$.total_requests')) as total_requests
    FROM {table_name}
    WHERE app_id IN ({placeholders}){date_clause}
    GROUP BY serv_worker, dt, JSON_EXTRACT(extra, '$.cluster')
    ORDER BY serv_worker, dt
    """
    
    session = session_instance()
    try:
        results = session.execute(
            text(query_text).execution_options(timeout=10),
            params
        ).mappings().all()
        
        stats_data = []
        for row in results:
            stats_data.append({
                'serv_worker': row['serv_worker'],
                'dt': row['dt'],
                'cluster': row['cluster'],
                'prompt_tokens_len': float(row['prompt_tokens_len']) if row['prompt_tokens_len'] else 0.0,
                'output_tokens_len': float(row['output_tokens_len']) if row['output_tokens_len'] else 0.0,
                'total_requests': int(row['total_requests']) if row['total_requests'] else 0
            })
        
        return stats_data
        
    except TimeoutError as te:
        logger.error(f"查询{table_name}可视化统计数据超时: {str(te)}")
        return []
    except Exception as e:
        logger.error(f"查询{table_name}可视化统计数据失败: {str(e)}")
        return []
    finally:
        session.close()

#TODO: 用于benchmark job
def get_weekly_aggregated_stats(source: str, days: int = 7) -> List[Dict[str, Any]]:
    """获取最近指定天数内的数据，按 app_id、user_scenario、serv_model、serv_worker 分组，
    """
    return []