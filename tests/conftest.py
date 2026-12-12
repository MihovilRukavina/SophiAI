"""Shared fixtures for the sophiAI tests. Each test gets a fresh temporary database (and
policy index), so tests that change data cannot affect each other."""

import re
import zlib
from datetime import datetime

import pytest
from fake_llm import FakeLLM
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from agent.agent import SophiAgent
from app.db import make_engine
from app.deps import get_agent, get_db
from app.main import app
from app.models import Customer
from app.routers import console
from app.seed import seed
from rag.index import build_index
from tools.context import ToolContext


@pytest.fixture
def engine(tmp_path):
    engine = make_engine(tmp_path / "test.db")
    seed(engine)
    return engine


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


@pytest.fixture
def agent_for(engine, session):
    """agent_for("Marko K.", *scripted responses) -> (SophiAgent, FakeLLM, conversation id)."""

    def make(name: str, *responses):
        llm = FakeLLM(*responses)
        agent = SophiAgent(llm, sessionmaker(engine), model="claude-haiku-5-5")
        customer_id = session.scalars(select(Customer.id).where(Customer.name == name)).one()
        return agent, llm, agent.start_conversation(customer_id)

    return make


@pytest.fixture
def api(engine, monkeypatch):
    """(TestClient, FakeLLM) for the whole app on the temp database. No real API call is
    possible: the agent uses the fake client; script it with llm.responses.append(...)."""

    def db():
        with Session(engine) as session:
            yield session

    llm = FakeLLM()
    agent = SophiAgent(llm, sessionmaker(engine), model="claude-haiku-5-5")
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_agent] = lambda: agent
    monkeypatch.setattr(console, "CONSOLE_TOKEN", "test-console-token")
    # raise_server_exceptions=False: get the 500 response the browser would get, not the error
    yield TestClient(app, raise_server_exceptions=False), llm
    app.dependency_overrides.clear()


@pytest.fixture
def ctx_for(session):
    """ctx_for("Marko K.") -> ToolContext for that seeded customer, with a fixed clock."""

    def make(name: str, conversation_id: str = "conv-1") -> ToolContext:
        customer_id = session.scalars(select(Customer.id).where(Customer.name == name)).one()
        now = datetime(2026, 12, 10, 12, 0)
        return ToolContext(session, customer_id, conversation_id, now=lambda: now)

    return make


def fake_embed(texts: list[str]) -> list[list[float]]:
    """Bag of words hashed into 256 buckets: deterministic, instant, no model download."""
    vectors = []
    for text in texts:
        vector = [0.0] * 256
        for word in re.findall(r"\w+", text.lower()):
            vector[zlib.crc32(word.encode()) % 256] += 1
        vectors.append(vector)
    return vectors


@pytest.fixture
def embed():
    return fake_embed


@pytest.fixture
def policy_index(tmp_path):
    """A temporary Chroma dir with the h2 index built by fake_embed. Returns the dir."""
    chroma_dir = tmp_path / "chroma"
    build_index("h2", embed=fake_embed, chroma_dir=chroma_dir)
    return chroma_dir
