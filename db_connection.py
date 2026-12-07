from contextlib import contextmanager
from database import get_db_connection

@contextmanager
def database_connection():
    conn = get_db_connection()
    try:
        yield conn
    finally:
        conn.close()