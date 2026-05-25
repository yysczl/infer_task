import time
from db.rds.mysql.busi_session import session_instance as busi_session_instance
from typing import Optional, List
from sqlalchemy import text
from db.rds.models.busi_instance_model import BusiInstance
from sqlalchemy.exc import TimeoutError
from utils.logger import logger

def save_busi_instance(
    user_tag: Optional[str],
    busi_id: str,
    busi_status: int,
    busi_type: int,
    busi_instance: str
) -> bool:

    session = busi_session_instance()
    current_time = int(time.time()*1000)

    try:
        session.begin()
        insert_text = """
        INSERT INTO job_service_status 
        (user_tag, busi_id, busi_status, busi_type, busi_instance, create_time, update_time)
        VALUES 
        (:user_tag, :busi_id, :busi_status, :busi_type, :busi_instance, :create_time, :update_time)
        ON DUPLICATE KEY UPDATE
        user_tag = VALUES(user_tag),
        busi_status = VALUES(busi_status),
        busi_instance = VALUES(busi_instance),
        update_time = VALUES(update_time)
        """
        
        session.execute(text(insert_text).execution_options(timeout=5), {
            'user_tag': user_tag,
            'busi_id': busi_id,
            'busi_status': busi_status,
            'busi_type': busi_type,
            'busi_instance': busi_instance,
            'create_time': current_time,
            'update_time': current_time
        })
        
        session.commit()
        return True
    except TimeoutError as te:
        session.rollback()
        logger.error(f"创建或更新状态记录超时: {str(te)}")
        return False
    except Exception as e:
        session.rollback()
        logger.error(f"创建或更新状态记录失败: {str(e)}")
        return False
    finally:
        session.close()

def delete_busi_instance(
    busi_id: str,
    busi_type: int
) -> bool:
    session = busi_session_instance()
    try:
        session.begin()
        delete_text = """
        DELETE FROM job_service_status 
        WHERE busi_id = :busi_id AND busi_type = :busi_type
        """
        params = {
            'busi_id': busi_id,
            'busi_type': busi_type
        }
        result = session.execute(text(delete_text).execution_options(timeout=5), params)
        session.commit()
        return result.rowcount > 0
    except TimeoutError as te:
        session.rollback()
        logger.error(f"删除记录超时: {str(te)}")
        return False
    except Exception as e:
        session.rollback()
        logger.error(f"删除记录失败: {str(e)}")
        return False
    finally:
        session.close()
        
def get_all_busi_instances() -> List[BusiInstance]:
    query_text = """
    SELECT * FROM job_service_status 
    """
    session = busi_session_instance()
    try:
        results = session.execute(text(query_text).execution_options(timeout=2), {}).mappings().all()
    except TimeoutError as te:
        logger.error(f"查询所有服务记录超时: {str(te)}")
        return []
    except Exception as e:
        logger.error(f"查询所有服务记录失败: {str(e)}")
        return []
    finally:
        session.close()

    records = []
    for row in results:
        record = BusiInstance()
        record.id = row['id']
        record.user_tag = row['user_tag']
        record.busi_id = row['busi_id']
        record.busi_status = row['busi_status']
        record.busi_type = row['busi_type']
        record.busi_instance = row['busi_instance']
        record.create_time = row['create_time']
        record.update_time = row['update_time']
        records.append(record)

    return records

def cleanup_old_records(days: int = 30):
    # 从当前时间减去这个值就得到了30天前的时间戳
    cutoff_time = int((time.time()- days * 86400) * 1000)
    
    delete_text = """
    DELETE FROM job_service_status 
    WHERE update_time < :cutoff_time
    """
    session = busi_session_instance()
    try:
        session.begin()
        session.execute(text(delete_text).execution_options(timeout=5), {
            'cutoff_time': cutoff_time
        })
        session.commit()
    except TimeoutError as te:
        session.rollback()
        logger.error(f"清理旧记录超时: {str(te)}")
    except Exception as e:
        session.rollback()
        logger.error(f"清理旧记录失败: {str(e)}")
    finally:
        session.close()
