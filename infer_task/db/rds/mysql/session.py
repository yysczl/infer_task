from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

engine = create_engine('mysql+pymysql://root:123456@localhost:3386/infer_performance')
Session = sessionmaker(bind=engine)

def session_instance():
    return Session