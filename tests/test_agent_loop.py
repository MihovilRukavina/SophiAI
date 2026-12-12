import logging

import anthropic
import httpx2
from fake_llm import message, reply, tool_call, tool_results
from sqlalchemy import select

from agent.agent import MAX_MODEL_CALLS, load_history
from app.models import Conversation, Handoff, TraceEvent

QUESTION = "Why is my November bill so high?"


def status_of(session, conversation_id):
    return session.scalar(select(Conversation.status).where(Conversation.id == conversation_id))


def test_multi_step_turn(agent_for, session):
    agent, llm, conv = agent_for(
        "Marko K.",
        tool_call("get_customer"),
        tool_call("get_bill_breakdown", month="2026-11"),
        reply("Your November bill is 52.40 EUR because of data roaming in Bosnia and Herzegovina."),
    )
    answer = agent.send_message(conv, QUESTION)

    assert (answer.status, answer.conversation_id) == ("answered", conv)
    assert answer.text.startswith("Your November bill is 52.40 EUR")
    assert len(llm.requests) == 3
    first = llm.requests[0]
    assert first["messages"] == [{"role": "user", "content": [{"type": "text", "text": QUESTION}]}]
    assert "HR-48213" in first["system"] and first["model"] == "claude-haiku-5-5"
    [(customer, is_error)] = tool_results(llm.requests[1])
    assert customer["name"] == "Marko K." and not is_error
    [(bill, _)] = tool_results(llm.requests[2])
    assert bill["total_eur"] == 52.4
    # The stored history replays exactly what the model saw, plus its final answer.
    history = load_history(session, conv)
    assert [m["role"] for m in history] == ["user", "assistant"] * 3
    assert llm.requests[2]["messages"] == history[:-1]


def test_too_many_model_calls_escalate_with_low_confidence(agent_for, session):
    calls = [tool_call("get_customer") for _ in range(MAX_MODEL_CALLS)]
    agent, llm, conv = agent_for("Marko K.", *calls)
    answer = agent.send_message(conv, "Hi")

    assert len(llm.requests) == MAX_MODEL_CALLS  # stopped, no ninth call
    assert (answer.status, answer.text) == ("handed_off", "A human agent will reply shortly.")
    handoff = session.scalars(select(Handoff)).one()
    assert (handoff.reason, handoff.conversation_id) == ("low_confidence", conv)
    assert status_of(session, conv) == "human"
    errors = session.scalars(select(TraceEvent.result_summary).where(TraceEvent.type == "error"))
    assert any("8 model calls" in e for e in errors)


def test_tool_error_goes_back_to_the_model_and_it_recovers(agent_for):
    agent, llm, conv = agent_for(
        "Marko K.",
        tool_call("get_bill_breakdown", month="November"),
        tool_call("get_bill_breakdown", month="2026-11"),
        reply("Your November bill is 52.40 EUR."),
    )
    answer = agent.send_message(conv, "How much is my November bill?")

    [(bad, is_error)] = tool_results(llm.requests[1])
    assert is_error and bad["error_code"] == "invalid_arguments"
    [(good, is_error)] = tool_results(llm.requests[2])
    assert not is_error and good["total_eur"] == 52.4
    assert answer.status == "answered"


def test_api_error_returns_a_short_apology(agent_for, session, caplog):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    agent, llm, conv = agent_for("Lucija B.", anthropic.APIConnectionError(request=request))
    with caplog.at_level(logging.WARNING):
        answer = agent.send_message(conv, "Kako aktivirati eSIM?")

    assert answer.status == "error"
    assert answer.text.startswith("Oprostite")  # Lucija's language on file is hr
    assert "APIConnectionError" in caplog.text
    error = session.scalars(select(TraceEvent).where(TraceEvent.type == "error")).one()
    assert error.result_summary.startswith("APIConnectionError")
    assert status_of(session, conv) == "ai"  # nothing escalated, she can just try again


def test_a_reply_without_text_is_an_error_not_an_empty_bubble(agent_for, session):
    agent, _, conv = agent_for("Marko K.", message(stop_reason="refusal"))
    answer = agent.send_message(conv, QUESTION)

    assert answer.status == "error" and answer.text.startswith("Sorry, something went wrong")
    assert status_of(session, conv) == "ai"
