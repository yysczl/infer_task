from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy import Column, JSON, Integer, String, TIMESTAMP, BigInteger, func

BUSI_TYPE_SERVICE = 1
BUSI_TYPE_CMD = 2
BUSI_TYPE_JOB = 3

Base = declarative_base()

class BusiInstance(Base):
    __tablename__ = 'job_service_status'
    id = Column(Integer, primary_key=True)
    user_tag = Column(String)
    busi_id = Column(String)
    busi_status = Column(Integer)
    busi_type = Column(Integer)
    busi_instance = Column(String)
    create_time = Column(BigInteger)
    update_time = Column(BigInteger)