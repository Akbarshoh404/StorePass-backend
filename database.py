import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# Loaded here (not just in main.py) since alembic/env.py imports this module
# directly, without ever going through main.py/config.py.
load_dotenv()

# Overridable — local dev defaults to a SQLite file; a deployment points this
# at a real database instead (e.g. a Postgres URL from Neon/Supabase).
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./storepass.db")

# check_same_thread is a SQLite-only connect arg — passing it to psycopg2 (or
# any other driver) raises a TypeError.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
