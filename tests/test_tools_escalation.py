from sqlalchemy import select

from app.models import Handoff
from tools.registry import execute_tool

ROAMING = {
    "reason": "refund_request",
    "summary": "Marko K. asks for a credit on 38.90 EUR roaming.",
}


def test_escalation_writes_one_waiting_handoff(ctx_for, session):
    ctx = ctx_for("Marko K.")
    result = execute_tool("escalate_to_human", ROAMING, ctx)
    handoff = session.scalars(select(Handoff)).one()
    assert result == {"ok": True, "handoff_id": handoff.id, "queue_position": 1}
    assert (handoff.status, handoff.customer_id, handoff.conversation_id) == (
        "waiting", ctx.customer_id, "conv-1",
    )  # fmt: skip


def test_second_call_in_the_same_conversation_returns_the_same_handoff(ctx_for, session):
    ctx = ctx_for("Marko K.")
    first = execute_tool("escalate_to_human", ROAMING, ctx)
    again = execute_tool("escalate_to_human", {**ROAMING, "reason": "customer_frustrated"}, ctx)
    assert again == first
    assert len(session.scalars(select(Handoff)).all()) == 1


def test_other_conversations_queue_behind(ctx_for):
    execute_tool("escalate_to_human", ROAMING, ctx_for("Marko K."))
    other = {"reason": "no_known_outage", "summary": "Ivan M.: no data in Split, ticket open."}
    result = execute_tool("escalate_to_human", other, ctx_for("Ivan M.", "conv-2"))
    assert result["queue_position"] == 2


def test_invalid_reason_or_summary_is_refused(ctx_for, session):
    ctx = ctx_for("Marko K.")
    for bad in ({**ROAMING, "reason": "free_money"}, {**ROAMING, "summary": "x" * 801}):
        assert execute_tool("escalate_to_human", bad, ctx)["error_code"] == "invalid_arguments"
    assert session.scalars(select(Handoff)).all() == []
