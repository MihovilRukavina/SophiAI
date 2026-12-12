"""The two things the API endpoints get injected. Tests override both (app.dependency_overrides)
with a temporary database and a SophiAgent on the fake LLM client, so no test calls the API."""

from functools import cache

from agent.agent import SophiAgent, default_client
from app.db import SessionLocal


def get_db():
    """One database session per request, closed when the response is sent."""
    with SessionLocal() as session:
        yield session


@cache  # one agent (and one Anthropic HTTP client) for the whole process, made on first use
def get_agent() -> SophiAgent:
    return SophiAgent(default_client(), SessionLocal)
