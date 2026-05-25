def insert_entrys(session_factory, entrys):
    session = session_factory()
    session.begin()
    try:
        for entry in entrys:
            session.add(entry)
        session.commit()
    except:
        session.rollback()
    finally:
        session.close()

def text_query(session_factory, query_text, params):
    try:
        session = session_factory()
        results = session.execute(query_text, params).fetchall()
    finally:
        session.close()
    return results