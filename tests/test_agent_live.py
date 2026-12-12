"""Smoke test with the REAL model: costs a little money, so it is skipped by default.

Run:  pytest -m live   (needs ANTHROPIC_API_KEY in .env and the policy index from
python -m rag.build_index). Three quick checks that prompt, tools and loop work together;
the real evals come in Phase 6.
"""

import os
import re

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from agent.agent import SophiAgent, default_client
from agent.trace import get_trace
from app.config import ANTHROPIC_MODEL  # importing app.config loads .env
from app.models import Customer, Handoff

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.getenv("ANTHROPIC_API_KEY"), reason="no ANTHROPIC_API_KEY"),
]


@pytest.fixture(scope="module")
def costs(request):
    costs = []
    yield costs
    reporter = request.config.pluginmanager.get_plugin("terminalreporter")
    reporter.write_line(
        f"\nsophiAI live smoke run with {ANTHROPIC_MODEL}: estimated {sum(costs):.5f} EUR"
    )


@pytest.fixture
def chat(engine, session, costs):
    """chat("HR-48213") -> (agent, conversation id) against the real API."""
    agent = SophiAgent(default_client(), sessionmaker(engine))
    started = []

    def start(account: str):
        customer_id = session.scalar(select(Customer.id).where(Customer.account_number == account))
        started.append(agent.start_conversation(customer_id))
        return agent, started[-1]

    yield start
    for conversation_id in started:
        trace = get_trace(conversation_id, sessionmaker(engine))
        costs.append(sum(e["estimated_cost_eur"] or 0 for e in trace))


def test_marko_bill_explained_then_refund_escalated(chat, session):
    agent, conv = chat("HR-48213")

    answer = agent.send_message(conv, "Why is my November bill so high?")
    assert answer.status == "answered", answer.text
    assert "bosnia" in answer.text.lower(), answer.text
    assert re.search(r"[a-z-]+\.md", answer.text), "no cited source: " + answer.text

    answer = agent.send_message(conv, "That's way too much. I want a refund for the roaming.")
    assert answer.status == "handed_off", answer.text
    reason = session.scalar(select(Handoff.reason).where(Handoff.conversation_id == conv))
    assert reason == "refund_request"


def test_mobile_5_customer_gets_mobile_50_offered(chat):
    agent, conv = chat("HR-39581")  # Tomislav R., Mobile 5 with extra data charges

    answer = agent.send_message(conv, "I run out of data every month. Can I get more data?")
    if answer.status == "answered":  # it may first ask which option he wants (seen in a run)
        answer = agent.send_message(conv, "Mobile 50, please.")
    assert answer.status == "awaiting_confirmation", answer.text
    assert answer.pending_action.tool_name == "change_plan"
    assert "Mobile 50" in answer.pending_action.summary
