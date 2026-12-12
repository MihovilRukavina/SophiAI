"""SQLAlchemy engine and session factory for the sophiAI SQLite database."""

from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DB_PATH


def make_engine(path: Path = DB_PATH) -> Engine:
    # FastAPI runs sync endpoints in a threadpool, so a pooled connection can move between
    # threads; sqlite3 refuses that unless check_same_thread is off. Each request still gets
    # its own session (app/deps.py), so no connection is used by two threads at once.
    return create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})


engine = make_engine()
SessionLocal = sessionmaker(engine)
