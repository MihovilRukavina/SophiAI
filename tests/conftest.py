"""Shared fixtures for the sophiAI tool tests. Each test gets a fresh temporary database
seeded by the real seed script, so tests that change data cannot affect each other."""

from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import make_engine
from app.models import Customer
from app.seed import seed
from tools.context import ToolContext


@pytest.fixture
def session(tmp_path):
    engine = make_engine(tmp_path / "test.db")
    seed(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def ctx_for(session):
    """ctx_for("Marko K.") -> ToolContext for that seeded customer, with a fixed clock."""

    def make(name: str, conversation_id: str = "conv-1") -> ToolContext:
        customer_id = session.scalars(select(Customer.id).where(Customer.name == name)).one()
        now = datetime(2026, 12, 10, 12, 0)
        return ToolContext(session, customer_id, conversation_id, now=lambda: now)

    return make
