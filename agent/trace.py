"""sophiAI trace: one trace_events row per step of a turn (model call, tool call, ...).

The human console (Phase 5) shows it, and it answers "why did sophiAI do that, how long did
it take and what did it cost?". It never stores the API key: nothing here ever sees it.
"""

import json
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import EUR_PER_USD, PRICES_USD_PER_MTOK, PROMPT_VERSION
from app.db import SessionLocal
from app.models import TraceEvent

MAX_SUMMARY_CHARS = 500


def estimate_cost_eur(model: str, input_tokens: int, output_tokens: int) -> float | None:
    if model not in PRICES_USD_PER_MTOK:
        return None
    price_in, price_out = PRICES_USD_PER_MTOK[model]
    usd = (input_tokens * price_in + output_tokens * price_out) / 1_000_000
    return round(usd * EUR_PER_USD, 6)


def truncate(value: str | dict | None) -> str | None:
    if isinstance(value, dict):
        value = json.dumps(value, ensure_ascii=False)
    if value is None or len(value) <= MAX_SUMMARY_CHARS:
        return value
    return value[:MAX_SUMMARY_CHARS] + "…"


class Tracer:
    """Numbers the steps of one turn and saves each one right away."""

    def __init__(
        self, session: Session, conversation_id: str, model: str, prompt_version=PROMPT_VERSION
    ):
        self.session = session
        self.conversation_id = conversation_id
        self.model = model
        self.prompt_version = prompt_version
        last_turn = session.scalar(
            select(func.max(TraceEvent.turn)).where(TraceEvent.conversation_id == conversation_id)
        )
        self.turn = (last_turn or 0) + 1
        self.step = 0

    def log(
        self,
        type: str,
        tool_name: str | None = None,
        args: dict | None = None,
        result: str | dict | None = None,
        latency_ms: int | None = None,
        usage=None,  # the API response's usage, for llm_call events
    ) -> None:
        self.step += 1
        self.session.add(
            TraceEvent(
                conversation_id=self.conversation_id,
                turn=self.turn,
                step=self.step,
                type=type,
                tool_name=tool_name,
                args_json=None if args is None else json.dumps(args, ensure_ascii=False),
                result_summary=truncate(result),
                latency_ms=latency_ms,
                input_tokens=usage.input_tokens if usage else None,
                output_tokens=usage.output_tokens if usage else None,
                estimated_cost_eur=estimate_cost_eur(
                    self.model, usage.input_tokens, usage.output_tokens
                )
                if usage
                else None,
                model=self.model,
                prompt_version=self.prompt_version,
                created_at=datetime.now(),
            )
        )
        self.session.commit()  # saved before the next step, so a crash keeps what happened


def load_trace(session: Session, conversation_id: str) -> list[dict]:
    """Every step of the conversation, in order."""
    events = session.scalars(
        select(TraceEvent)
        .where(TraceEvent.conversation_id == conversation_id)
        .order_by(TraceEvent.turn, TraceEvent.step)
    )
    return [{c.name: getattr(e, c.name) for c in TraceEvent.__table__.columns} for e in events]


def get_trace(conversation_id: str, session_factory: sessionmaker = SessionLocal) -> list[dict]:
    with session_factory() as session:
        return load_trace(session, conversation_id)
