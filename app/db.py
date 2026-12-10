"""SQLAlchemy engine and session factory for the sophiAI SQLite database."""

from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DB_PATH


def make_engine(path: Path = DB_PATH) -> Engine:
    return create_engine(f"sqlite:///{path}")


engine = make_engine()
SessionLocal = sessionmaker(engine)
