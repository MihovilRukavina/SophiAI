"""Two-step confirmation for sophiAI action tools.

Why: an LLM can misunderstand the customer, or be talked into an action by a message like
"yes, and also do X". So an action tool never changes anything on its first call.

Step 1: the tool is called WITHOUT confirmation_token. It checks the business rules, saves
a pending_actions row (random token, tool name, exact arguments, customer, expires in 10
minutes, unused) and returns a plain-language summary. Nothing else changes.

Step 2: the tool is called again WITH the token and the same arguments. It runs only if the
token exists, belongs to this customer, conversation and tool, has not expired, and the arguments
are identical to step 1. The token is then marked used, so it works only once. The
pending_actions rows double as an audit log of what was confirmed.

Phase 2 had an honest limit: the token proves the mechanics (single use, expiry, bound to the
customer and the exact arguments), not that a human said yes, because the LLM saw the token
and could call step 2 itself. Phase 4 closes it: SophiAgent never shows the LLM the token,
hides confirmation_token from the tool schemas it sends, and refuses any tool call that
carries one. The only way to step 2 is SophiAgent.confirm_action, which the backend calls
when the customer presses Confirm. The token is also bound to its conversation.
"""

import json
import secrets
from collections.abc import Callable
from datetime import timedelta

from pydantic import Field
from sqlalchemy import select, update

from app.models import PendingAction
from tools.context import ToolContext, ToolInput, error

TOKEN_MINUTES = 10


class ActionInput(ToolInput):
    confirmation_token: str | None = Field(
        default=None,
        max_length=100,
        description="Leave out on the first call. Send it only after the customer has said yes "
        "to the summary, together with exactly the same other arguments.",
    )


def args_json(args: ActionInput) -> str:
    """The arguments without the token, as JSON with sorted keys, so equal args compare equal."""
    return json.dumps(args.model_dump(mode="json", exclude={"confirmation_token"}), sort_keys=True)


def two_step(
    ctx: ToolContext, tool_name: str, args: ActionInput, summary: str, execute: Callable[[], dict]
) -> dict:
    """Step 1 (no token): save a pending action. Step 2 (token): check it, then run execute()."""
    if args.confirmation_token is None:
        token = secrets.token_urlsafe(16)
        ctx.session.add(
            PendingAction(
                token=token,
                tool_name=tool_name,
                args_json=args_json(args),
                customer_id=ctx.customer_id,
                conversation_id=ctx.conversation_id,
                expires_at=ctx.now() + timedelta(minutes=TOKEN_MINUTES),
            )
        )
        ctx.session.commit()
        return {
            "ok": True,
            "status": "confirmation_required",
            "confirmation_token": token,
            "summary": summary,
            "expires_in_minutes": TOKEN_MINUTES,
        }

    action = ctx.session.scalars(
        select(PendingAction).where(PendingAction.token == args.confirmation_token)
    ).first()
    # Another customer's, conversation's or tool's token gets the same answer as a made-up one.
    if (
        action is None
        or action.customer_id != ctx.customer_id
        or action.conversation_id != ctx.conversation_id
        or action.tool_name != tool_name
    ):
        return error("invalid_token", "This confirmation is not valid. Ask the customer again.")
    if ctx.now() >= action.expires_at:
        return error(
            "token_expired", "The confirmation expired. Ask the customer to confirm again."
        )
    if action.args_json != args_json(args):
        return error(
            "arguments_changed",
            "The details differ from what the customer confirmed. Ask them to confirm again.",
        )
    # One conditional UPDATE marks the token used, so a double click cannot run the action twice.
    claimed = ctx.session.execute(
        update(PendingAction)
        .where(PendingAction.id == action.id, PendingAction.used.is_(False))
        .values(used=True)
    ).rowcount
    if not claimed:
        return error("token_used", "This confirmation was already used. Nothing was done again.")
    result = execute()
    ctx.session.commit()  # the change and the used token are saved together, or neither is
    return {"ok": True, "status": "done", "reference": f"ADT-{action.id:04d}", **result}
