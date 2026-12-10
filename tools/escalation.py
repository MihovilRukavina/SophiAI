"""Hand a conversation to a human. No confirmation step: escalating must always be possible."""

from typing import Literal

from pydantic import Field
from sqlalchemy import func, select

from app.models import Handoff
from tools.context import ToolContext, ToolInput


class EscalateArgs(ToolInput):
    reason: Literal[
        "refund_request",
        "contract_termination",
        "customer_frustrated",
        "low_confidence",
        "no_known_outage",
        "other",
    ]
    summary: str = Field(
        min_length=1,
        max_length=800,
        description="For the human agent: what the customer wants and what you already checked.",
    )


def escalate_to_human(ctx: ToolContext, args: EscalateArgs) -> dict:
    # Idempotent: a second call in the same conversation returns the handoff already waiting.
    handoff = ctx.session.scalars(
        select(Handoff).where(
            Handoff.conversation_id == ctx.conversation_id, Handoff.status == "waiting"
        )
    ).first()
    if handoff is None:
        handoff = Handoff(
            conversation_id=ctx.conversation_id,
            customer_id=ctx.customer_id,
            reason=args.reason,
            summary=args.summary,
            status="waiting",
            created_at=ctx.now(),
        )
        ctx.session.add(handoff)
        ctx.session.commit()
    # Queue position: waiting handoffs created before this one, plus this one.
    position = ctx.session.scalar(
        select(func.count(Handoff.id)).where(Handoff.status == "waiting", Handoff.id <= handoff.id)
    )
    return {"ok": True, "handoff_id": handoff.id, "queue_position": position}
