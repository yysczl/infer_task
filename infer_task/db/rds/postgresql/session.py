from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ip = ".".join(["10", "33", "5", "86"])
engine = create_engine(f'postgresql+psycopg2://postgres:123456@{ip}:13456/postgres')
Session = sessionmaker(bind=engine)

def session_instance():
    return Session