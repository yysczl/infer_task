from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy import Column, JSON, Integer, String, Float

Base = declarative_base()

class ZroleDailyStats(Base):
    __tablename__ = 'zrole_daily_stats'
    id = Column(Integer, primary_key=True)
    app_id = Column(String)
    user_scenario = Column(String)
    serv_model = Column(String)
    serv_worker = Column(String)
    prompt_tokens_len = Column(Float)
    output_tokens_len = Column(Float)
    dt = Column(Integer)
    extra = Column(JSON)

class ZlmDailyStats(Base):
    __tablename__ = 'zlm_daily_stats'
    id = Column(Integer, primary_key=True)
    app_id = Column(String)
    user_scenario = Column(String)
    serv_model = Column(String)
    serv_worker = Column(String)
    prompt_tokens_len = Column(Float)
    output_tokens_len = Column(Float)
    dt = Column(Integer)
    extra = Column(JSON)