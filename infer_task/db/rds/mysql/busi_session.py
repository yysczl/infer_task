from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from utils.common import is_alpha

if is_alpha():
    engine = create_engine('mysql+pymysql://root:123456@localhost:3386/job_service_status_test',
                          connect_args={"connect_timeout": 10},
                          pool_timeout=10,
                          pool_recycle=3600)
else:
    engine = create_engine('mysql+pymysql://root:123456@localhost:3386/job_service_status',
                          connect_args={"connect_timeout": 10},
                          pool_timeout=10,
                          pool_recycle=3600)

Session = sessionmaker(bind=engine)

def session_instance():
    return Session()