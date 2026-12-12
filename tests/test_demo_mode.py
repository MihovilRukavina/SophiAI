"""DEMO_MODE (app/demo.py): a public demo must not let strangers spend the API budget."""

from collections import defaultdict, deque
from datetime import datetime, timedelta

import pytest
from fake_llm import reply
from fastapi import HTTPException

from app import demo
from app.models import TraceEvent


@pytest.fixture
def demo_mode(monkeypatch):
    monkeypatch.setattr(demo, "DEMO_MODE", True)
    monkeypatch.setattr(demo, "_recent", defaultdict(deque))  # no counts from other tests


def start(client) -> str:
    return client.post("/api/conversations", json={"account_number": "HR-48213"}).json()[
        "conversation_id"
    ]


def say(client, conversation_id, text="Why is my bill so high?"):
    return client.post(f"/api/conversations/{conversation_id}/messages", json={"text": text})


def spent(session, conversation_id, eur, when):
    session.add(
        TraceEvent(
            conversation_id=conversation_id, turn=1, step=1, type="llm_call",
            estimated_cost_eur=eur, model="claude-haiku-5-5", prompt_version="system_v1",
            created_at=when,
        )
    )  # fmt: skip
    session.commit()


def test_the_rate_limit_stops_model_calls_from_one_ip(api, demo_mode, monkeypatch):
    client, llm = api
    monkeypatch.setattr(demo, "RATE_LIMIT", 2)
    llm.responses += [reply("Hi!"), reply("Hi again!")]
    conv = start(client)

    assert [say(client, conv).status_code for _ in range(3)] == [200, 200, 429]
    assert len(llm.requests) == 2


def test_the_rate_limit_counts_per_ip_and_forgets_old_requests(demo_mode):
    for second in range(demo.RATE_LIMIT):
        demo.check_rate_limit("1.2.3.4", now=second)
    with pytest.raises(HTTPException) as refused:
        demo.check_rate_limit("1.2.3.4", now=100)
    assert refused.value.status_code == 429

    demo.check_rate_limit("5.6.7.8", now=100)  # another visitor has their own limit
    demo.check_rate_limit("1.2.3.4", now=demo.RATE_WINDOW_S + 1)  # the oldest one expired


def test_the_daily_budget_stops_the_model(api, demo_mode, session):
    client, llm = api
    conv = start(client)
    spent(session, conv, demo.DEMO_DAILY_BUDGET_EUR, datetime.now())

    answer = say(client, conv).json()
    assert (answer["status"], answer["text"]) == ("error", demo.BUDGET_TEXT)
    assert llm.requests == []  # the model was never called


def test_under_budget_the_model_answers_and_long_messages_are_refused(api, demo_mode, session):
    client, llm = api
    llm.responses.append(reply("Hi!"))
    conv = start(client)
    spent(session, conv, 5.00, datetime.now() - timedelta(days=1))  # yesterday does not count

    assert say(client, conv, "x" * (demo.MAX_MESSAGE_CHARS + 1)).status_code == 422
    assert say(client, conv).json()["text"] == "Hi!"
