from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy import Column, Integer, String, Text

Base = declarative_base()

class ApiBusi(Base):
    __tablename__ = 'api_busi'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    business = Column(String)
    header = Column(Text)
    body = Column(Text)
