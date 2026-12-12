"""The human agent console API. Every endpoint needs the shared X-Console-Token header."""

import secrets
from datetime import date, datetime, time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from agent.agent import SophiAgent, save_message
from agent.trace import load_trace
from app.config import CONSOLE_TOKEN
from app.deps import get_agent, get_db
from app.models import ChatMessage, Conversation, Customer, Handoff, Plan, Subscription
from app.routers.customer import conversation_or_404, message_view
from app.schemas import ConversationDetail, MessageIn, QueueItem, Stats, StatusOut

SUMMARY_LABELS = ("Issue", "Cause found", "Customer wants", "Relevant policy")


def require_console_token(x_console_token: str = Header(default="")) -> None:
    # shortcut: one shared token for every human agent; use real logins (OIDC/SSO) with
    # per-agent accounts before anyone outside the demo uses the console.
    # compare_digest takes the same time however much of the token is right.
    if not CONSOLE_TOKEN or not secrets.compare_digest(
        x_console_token.encode(), CONSOLE_TOKEN.encode()
    ):
        raise HTTPException(401, "Missing or wrong console token")


router = APIRouter(
    prefix="/api/console", tags=["console"], dependencies=[Depends(require_console_token)]
)


def summary_parts(summary: str) -> dict[str, str]:
    """The 4-part handoff summary the prompt asks for, by label; a missing part stays ""."""
    parts = dict.fromkeys(SUMMARY_LABELS, "")
    for line in summary.splitlines():
        label, _, value = line.partition(":")
        if label.strip(" -*") in parts:
            parts[label.strip(" -*")] = value.strip(" *")
    return parts


def messages_of(db: Session, conversation: Conversation) -> list[dict]:
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation.id)
        .order_by(ChatMessage.id)
    )
    return message_view(rows, db.get(Customer, conversation.customer_id).language, internal=True)


def human_conversation_or_409(db: Session, conversation_id: str) -> Conversation:
    conversation = conversation_or_404(db, conversation_id)
    if conversation.status != "human":
        raise HTTPException(409, f"The conversation is '{conversation.status}', not 'human'")
    return conversation


@router.get("/stats", response_model=Stats, summary="Today's numbers for the top bar")
def stats(db: Session = Depends(get_db)):
    midnight = datetime.combine(date.today(), time.min)
    today = select(Conversation.id).where(
        Conversation.created_at >= midnight,
        Conversation.id.in_(select(ChatMessage.conversation_id)),
    )
    total = db.scalar(select(func.count()).select_from(today.subquery()))
    handed_off = db.scalar(
        select(func.count(distinct(Handoff.conversation_id))).where(
            Handoff.conversation_id.in_(today)
        )
    )
    waiting = db.scalar(select(func.count(Handoff.id)).where(Handoff.status == "waiting"))
    resolved_pct = round(100 * (total - handed_off) / total, 1) if total else None
    return Stats(
        conversations_today=total, resolved_by_ai_pct=resolved_pct, waiting_for_human=waiting
    )


@router.get("/handoffs", response_model=list[QueueItem], summary="The handoff queue, oldest first")
def handoffs(status: Literal["waiting", "resolved"] = "waiting", db: Session = Depends(get_db)):
    rows = db.execute(
        select(Handoff, Customer.name)
        .outerjoin(Customer, Handoff.customer_id == Customer.id)
        .where(Handoff.status == status)
        .order_by(Handoff.created_at, Handoff.id)
    ).all()
    now = datetime.now()
    queue = []
    for handoff, name in rows:
        conversation = db.get(Conversation, handoff.conversation_id)
        customer_texts = [
            m["text"] for m in messages_of(db, conversation) if m["sender"] == "customer"
        ]
        queue.append(
            QueueItem(
                handoff_id=handoff.id,
                conversation_id=handoff.conversation_id,
                customer_name=name,
                reason=handoff.reason,
                preview=customer_texts[-1][:120] if customer_texts else "",
                waiting_seconds=int((now - handoff.created_at).total_seconds()),
            )
        )
    return queue


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetail,
    summary="Everything the human agent needs: customer, messages, summary and trace",
)
def conversation_detail(conversation_id: str, db: Session = Depends(get_db)):
    conversation = conversation_or_404(db, conversation_id)
    customer = db.get(Customer, conversation.customer_id)
    plan = db.scalar(
        select(Plan.name)
        .join(Subscription, Subscription.plan_id == Plan.id)
        .where(Subscription.customer_id == customer.id, Subscription.status == "active")
    )
    handoff = db.scalars(
        select(Handoff)
        .where(Handoff.conversation_id == conversation_id)
        .order_by(Handoff.id.desc())
    ).first()
    handoff_out = None
    if handoff:
        handoff_out = {
            "id": handoff.id,
            "reason": handoff.reason,
            "status": handoff.status,
            "created_at": handoff.created_at,
            "summary": handoff.summary,
            "parts": summary_parts(handoff.summary),
        }
    return {
        "status": conversation.status,
        "customer": {
            "name": customer.name,
            "account_number": customer.account_number,
            "plan": plan,
            "city": customer.city,
        },
        "messages": messages_of(db, conversation),
        "handoff": handoff_out,
        "trace": load_trace(db, conversation_id),
    }


@router.post(
    "/conversations/{conversation_id}/reply",
    response_model=StatusOut,
    summary="Send a message to the customer as a human agent",
)
def reply(conversation_id: str, body: MessageIn, db: Session = Depends(get_db)):
    human_conversation_or_409(db, conversation_id)
    save_message(db, conversation_id, "human_agent", [{"type": "text", "text": body.text}])
    return StatusOut(status="human")


@router.post(
    "/conversations/{conversation_id}/return-to-ai",
    response_model=StatusOut,
    summary="Hand the conversation back to sophiAI and resolve its handoff",
)
def return_to_ai(
    conversation_id: str, db: Session = Depends(get_db), agent: SophiAgent = Depends(get_agent)
):
    human_conversation_or_409(db, conversation_id)
    agent.return_to_ai(conversation_id)
    return StatusOut(status="ai")


@router.post(
    "/handoffs/{handoff_id}/resolve",
    response_model=StatusOut,
    summary="Resolve a handoff and close its conversation",
)
def resolve(handoff_id: int, db: Session = Depends(get_db)):
    handoff = db.get(Handoff, handoff_id)
    if handoff is None:
        raise HTTPException(404, "Unknown handoff")
    if handoff.status != "waiting":
        raise HTTPException(409, "This handoff is already resolved")
    handoff.status = "resolved"
    db.get(Conversation, handoff.conversation_id).status = "closed"
    db.commit()
    return StatusOut(status="closed")
