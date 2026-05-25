from db.rds.mysql.busi_session import session_instance
from typing import Optional, List, Dict, Any
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError
from utils.logger import logger

def get_all_api_busi() -> List[Dict[str, Any]]:
    query_text = """
    SELECT id, business, header, body FROM api_busi
    """
    session = session_instance()
    try:
        results = session.execute(text(query_text).execution_options(timeout=5), {}).mappings().all()
    except TimeoutError as te:
        logger.error(f"查询业务方数据超时: {str(te)}")
        return []
    except Exception as e:
        logger.error(f"查询业务方数据失败: {str(e)}")
        return []
    finally:
        session.close()

    records = []
    for row in results:
        record = {
            'id': row['id'],
            'business': row['business'],
            'header': row['header'],
            'body': row['body']
        }
        records.append(record)
    return records


def add_api_busi(business: str, header: str, body: str) -> Optional[int]:
    session = session_instance()
    try:
        session.begin()
        insert_text = """
        INSERT INTO api_busi (business, header, body)
        VALUES (:business, :header, :body)
        """
        result = session.execute(text(insert_text).execution_options(timeout=5), {
            'business': business,
            'header': header,
            'body': body
        })
        session.commit()
        # 获取最后插入的ID
        last_id_result = session.execute(text("SELECT LAST_INSERT_ID()")).scalar()
        return last_id_result
    except TimeoutError as te:
        session.rollback()
        logger.error(f"新增业务方数据超时: {str(te)}")
        return None
    except Exception as e:
        session.rollback()
        logger.error(f"新增业务方数据失败: {str(e)}")
        return None
    finally:
        session.close()


def update_api_busi(id: int, business: str, header: str, body: str) -> bool:
    session = session_instance()
    try:
        session.begin()
        update_text = """
        UPDATE api_busi 
        SET business = :business, header = :header, body = :body
        WHERE id = :id
        """
        result = session.execute(text(update_text).execution_options(timeout=5), {
            'id': id,
            'business': business,
            'header': header,
            'body': body
        })
        session.commit()
        return result.rowcount > 0
    except TimeoutError as te:
        session.rollback()
        logger.error(f"更新业务方数据超时: {str(te)}")
        return False
    except Exception as e:
        session.rollback()
        logger.error(f"更新业务方数据失败: {str(e)}")
        return False
    finally:
        session.close()
