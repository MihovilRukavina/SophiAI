"""What every sophiAI tool receives besides its arguments, plus the shared error format."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import TODAY
from app.models import Subscription


@dataclass
class ToolContext:
    """Set by the backend for each conversation. The LLM can never change any of it.

    customer_id comes from the logged-in session, so a tool can only ever touch the
    customer in the current conversation, whatever the LLM writes in its arguments.
    """

    session: Session
    customer_id: int
    conversation_id: str
    today: date = TODAY
    now: Callable[[], datetime] = datetime.now  # tests inject a fake clock for token expiry


class ToolInput(BaseModel):
    """Base for tool arguments. Unknown fields (for example customer_id) are refused."""

    model_config = ConfigDict(extra="forbid")


def error(code: str, message: str) -> dict:
    """The one failure shape: the LLM reads message and can relay it to the customer."""
    return {"ok": False, "error_code": code, "message": message}


def active_subscription(ctx: ToolContext) -> Subscription | None:
    return ctx.session.scalars(
        select(Subscription).where(
            Subscription.customer_id == ctx.customer_id, Subscription.status == "active"
        )
    ).first()
