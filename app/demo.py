"""Protection for a public sophiAI demo (DEMO_MODE=true), so strangers cannot spend the API budget.

Checked before every request that can call the model (a message, Confirm or Cancel):
- a rate limit per IP address,
- a shorter maximum message length,
- a GLOBAL daily budget: today's estimated_cost_eur in trace_events. Once it is reached, sophiAI
  answers with BUDGET_TEXT and the model is not called.
The hard cap is still the monthly spending limit in the Anthropic Console (docs/deploy.md).
"""

from collections import defaultdict, deque
from datetime import date, datetime
from datetime import time as clock_time
from time import monotonic

from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agent.agent import AgentReply
from app.config import ANTHROPIC_MODEL, DEMO_DAILY_BUDGET_EUR, DEMO_MODE, PRICES_USD_PER_MTOK
from app.models import Conversation, TraceEvent

RATE_LIMIT = 20  # requests that can call the model, per IP ...
RATE_WINDOW_S = 10 * 60  # ... per 10 minutes
MAX_MESSAGE_CHARS = 500
BUDGET_TEXT = "The sophiAI demo has used up its budget for today. Please try again tomorrow."

if DEMO_MODE and ANTHROPIC_MODEL not in PRICES_USD_PER_MTOK:
    # A model without a price gets no cost in the trace, so the budget would never be reached.
    raise RuntimeError(f"DEMO_MODE needs a model priced in app/config.py, not {ANTHROPIC_MODEL}")

# shortcut: in memory and per process, so a restart forgets it and two server processes would
# count separately; move it to Redis or the platform's rate limiting before running more.
_recent: dict[str, deque[float]] = defaultdict(deque)


def check_rate_limit(ip: str, now: float) -> None:
    recent = _recent[ip]
    while recent and recent[0] <= now - RATE_WINDOW_S:
        recent.popleft()
    if len(recent) >= RATE_LIMIT:
        raise HTTPException(429, "Too many messages for the demo. Please wait a few minutes.")
    recent.append(now)


def spent_today_eur(db: Session) -> float:
    start_of_today = datetime.combine(date.today(), clock_time.min)  # real date, not config.TODAY
    query = select(func.sum(TraceEvent.estimated_cost_eur))
    return db.scalar(query.where(TraceEvent.created_at >= start_of_today)) or 0.0


def demo_guard(
    request: Request, db: Session, conversation: Conversation, text: str = ""
) -> AgentReply | None:
    """None to go on, or the reply to send instead of calling the model (budget used up).
    Raises 422 for a too long message and 429 over the rate limit. Does nothing outside DEMO_MODE.
    """
    if not DEMO_MODE:
        return None
    if len(text) > MAX_MESSAGE_CHARS:
        raise HTTPException(422, f"Demo messages are at most {MAX_MESSAGE_CHARS} characters.")
    check_rate_limit(request.client.host if request.client else "unknown", monotonic())
    # A conversation a human owns never calls the model, so the budget does not block it.
    if conversation.status == "ai" and spent_today_eur(db) >= DEMO_DAILY_BUDGET_EUR:
        return AgentReply(BUDGET_TEXT, "error", conversation.id)
    return None
