from fake_llm import reply, tool_call
from sqlalchemy import select

from agent.agent import load_history
from app.config import RAG_MIN_SCORE
from app.models import Conversation, Handoff, TraceEvent
from tools import rag_search
from tools.registry import execute_tool

HANDED_OFF = "A human agent will reply shortly."


def status_of(session, conversation_id):
    return session.scalar(select(Conversation.status).where(Conversation.id == conversation_id))


def downgrade_ivan(agent_for):
    """Ivan (Mobile 50) asks for a cheaper plan; the scripted model forgets to escalate."""
    agent, llm, conv = agent_for(
        "Ivan M.",
        tool_call("change_plan", new_plan_id="mobile-5"),
        reply("Sorry, I can't move you to a cheaper plan myself."),
    )
    return agent, llm, conv, agent.send_message(conv, "Please move me to Mobile 5.")


def test_requires_human_forces_an_escalation(agent_for, session):
    _, _, conv, answer = downgrade_ivan(agent_for)

    assert answer.status == "handed_off"
    assert answer.text == f"Sorry, I can't move you to a cheaper plan myself.\n\n{HANDED_OFF}"
    handoff = session.scalars(select(Handoff)).one()
    assert (handoff.reason, handoff.conversation_id) == ("other", conv)
    assert handoff.summary.startswith("Issue: Please move me to Mobile 5.")
    assert "requires_human" in handoff.summary
    assert status_of(session, conv) == "human"
    assert session.scalar(select(TraceEvent.tool_name).where(TraceEvent.type == "escalation"))


def test_after_handoff_the_model_is_not_called(agent_for, session):
    agent, llm, conv, _ = downgrade_ivan(agent_for)
    calls = len(llm.requests)

    answer = agent.send_message(conv, "Hello? Anyone there?")
    assert (answer.status, answer.text) == ("handed_off", HANDED_OFF)
    assert len(llm.requests) == calls
    assert load_history(session, conv)[-1]["content"][0]["text"] == "Hello? Anyone there?"


def test_return_to_ai_switches_back(agent_for, session):
    agent, llm, conv, _ = downgrade_ivan(agent_for)
    agent.return_to_ai(conv)

    assert status_of(session, conv) == "ai"
    assert session.scalar(select(Handoff.status)) == "resolved"
    llm.responses.append(reply("Hi again! How can I help?"))
    assert agent.send_message(conv, "Hi").status == "answered"


def test_model_escalation_hands_off_with_the_models_own_text(agent_for, session):
    summary = (
        "Issue: bill shock\nCause found: roaming\nCustomer wants: refund\nRelevant policy: §4.2"
    )
    agent, _, conv = agent_for(
        "Marko K.",
        tool_call("escalate_to_human", reason="refund_request", summary=summary),
        reply("I've passed this to a colleague who will decide on a credit."),
    )
    answer = agent.send_message(conv, "I want my money back!")

    assert answer.status == "handed_off" and answer.text.startswith("I've passed this")
    assert session.scalar(select(Handoff.reason)) == "refund_request"


def test_three_tool_errors_escalate_with_low_confidence(agent_for, session):
    bad = [tool_call("get_bill_breakdown", month="last month") for _ in range(3)]
    agent, llm, conv = agent_for("Marko K.", *bad)
    answer = agent.send_message(conv, "My bill?")

    assert len(llm.requests) == 3 and answer.status == "handed_off"
    assert session.scalar(select(Handoff.reason)) == "low_confidence"


def test_rag_search_flags_low_confidence_below_the_threshold(ctx_for, monkeypatch):
    ctx = ctx_for("Marko K.")
    for score, expected in ((RAG_MIN_SCORE - 0.01, True), (RAG_MIN_SCORE + 0.01, False)):
        hits = [{"source": "roaming-policy.md §2.1", "text": "...", "score": score}]
        monkeypatch.setattr(rag_search, "search", lambda query, top_k, hits=hits: hits)
        result = execute_tool("rag_search", {"query": "Netflix price"}, ctx)
        assert result["low_confidence"] is expected
