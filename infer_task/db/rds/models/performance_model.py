from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy import Column, JSON, Integer, String, TIMESTAMP, BigInteger, func

Base = declarative_base()
benchmark_column = ['id', 'business', 'base_model', 'model_version', 'gpu_type', 'num_gpus', 'llm_framework', 'create_time', 'update_time', 'performance_info']
evaluation_column = []


class PolyBenchmark(Base):
    __tablename__ = 'poly_benchmark'
    id = Column(Integer, primary_key=True)
    business = Column(String)
    base_model = Column(String)
    model_version = Column(String)
    gpu_type = Column(String)
    num_gpus = Column(Integer)
    llm_framework = Column(String)
    create_time = Column(BigInteger)
    update_time = Column(BigInteger)
    performance_info = Column(JSON)

class ZlmBenchmark(Base):
    __tablename__ = 'zlm_benchmark'
    id = Column(Integer, primary_key=True)
    business = Column(String)
    base_model = Column(String)
    model_version = Column(String)
    gpu_type = Column(String)
    num_gpus = Column(Integer)
    llm_framework = Column(String)
    create_time = Column(BigInteger)
    update_time = Column(BigInteger)
    performance_info = Column(JSON)