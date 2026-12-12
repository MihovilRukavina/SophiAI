"""The customer chat API. Demo only: there is no login, the customer is picked from a list.

The agent endpoints are plain `def`, not `async def`, on purpose: the Anthropic SDK call is
synchronous and takes seconds. FastAPI runs a `def` endpoint in its threadpool, so the server
keeps answering other requests (like the 3-second polls) meanwhile; the same blocking call
inside an `async def` would freeze the event loop for every user.
"""

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.agent import AgentReply, SophiAgent, public_note
from app.demo import demo_guard
from app.deps import get_agent, get_db
from app.models import ChatMessage, Conversation, Customer, PendingAction
from app.schemas import (
    ConversationCreated,
    DemoCustomer,
    MessageIn,
    MessageOut,
    NewConversation,
    TokenIn,
)

router = APIRouter(prefix="/api", tags=["customer"])

# The seeded edge-case customers (app/seed.py SCENARIOS), with what to try as each of them.
DEMO_HINTS = {
    "HR-48213": "Ask why your November bill is so high, then ask for a refund.",
    "HR-52107": "Say you want to cancel your contract.",
    "HR-60394": "Say your mobile internet stopped working.",
    "HR-71520": "Say your mobile internet is down.",
    "HR-83046": "Ask in Croatian how to set up your eSIM.",
    "HR-39581": "Say you keep running out of data and want a bigger plan.",
    "HR-57319": "Ask to move your technician visit on 15 December.",
}
SENDERS = {"user": "customer", "assistant": "sophiai", "human_agent": "human_agent"}


def conversation_or_404(db: Session, conversation_id: str) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(404, "Unknown conversation")
    return conversation


def message_view(rows, language: str, internal: bool = False) -> list[dict]:
    """The stored messages as chat bubbles, plus the names of the tools sophiAI used.

    Tool calls and tool results have no text, so they never become a bubble; their tool names
    go on the next sophiAI bubble. Customers see only the public text of backend notes; the
    console (internal=True) sees the notes as written, e.g. a confirmed action's result.
    """
    view, tools = [], []
    for row in rows:
        blocks = json.loads(row.content_json)
        tools += [b["name"] for b in blocks if b["type"] == "tool_use"]
        text = "\n\n".join(b["text"] for b in blocks if b["type"] == "text" and b["text"].strip())
        if row.role == "system" and not internal:
            text = public_note(text, language)
        if not text:
            continue
        sender = SENDERS.get(row.role, "system")
        bubble = {"id": row.id, "sender": sender, "text": text, "created_at": row.created_at}
        view.append({**bubble, "tools": tools if sender == "sophiai" else []})
        tools = []
    return view


@router.get(
    "/demo/customers",
    response_model=list[DemoCustomer],
    summary="Demo: the seeded customers to chat as",
)
def demo_customers(db: Session = Depends(get_db)):
    customers = db.scalars(select(Customer).where(Customer.account_number.in_(DEMO_HINTS)))
    by_account = {c.account_number: c for c in customers}
    return [
        DemoCustomer(account_number=a, name=by_account[a].name, city=by_account[a].city, hint=h)
        for a, h in DEMO_HINTS.items()
        if a in by_account
    ]


@router.post(
    "/conversations",
    response_model=ConversationCreated,
    status_code=201,
    summary="Start a conversation as a customer",
)
def create_conversation(
    body: NewConversation, db: Session = Depends(get_db), agent: SophiAgent = Depends(get_agent)
):
    customer_id = db.scalar(
        select(Customer.id).where(Customer.account_number == body.account_number)
    )
    if customer_id is None:
        raise HTTPException(404, "Unknown account number")
    return {"conversation_id": agent.start_conversation(customer_id)}


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AgentReply,
    summary="Send a customer message and get sophiAI's reply",
)
def send_message(
    conversation_id: str,
    body: MessageIn,
    request: Request,
    db: Session = Depends(get_db),
    agent: SophiAgent = Depends(get_agent),
):
    conversation = conversation_or_404(db, conversation_id)
    if conversation.status == "closed":
        raise HTTPException(409, "This conversation is closed")
    if blocked := demo_guard(request, db, conversation, body.text):
        return blocked
    return agent.send_message(conversation_id, body.text)


def answer_confirmation(
    conversation_id: str, token: str, request: Request, db: Session, answer
) -> AgentReply:
    conversation = conversation_or_404(db, conversation_id)
    if conversation.status == "closed":
        raise HTTPException(409, "This conversation is closed")
    pending = db.scalar(
        select(PendingAction.id).where(
            PendingAction.token == token,
            PendingAction.conversation_id == conversation_id,
            PendingAction.used.is_(False),
        )
    )
    if pending is None:  # unknown, already used, or from another conversation
        raise HTTPException(409, "There is nothing to confirm with this token")
    if blocked := demo_guard(request, db, conversation):
        return blocked
    return answer(conversation_id, token)


@router.post(
    "/conversations/{conversation_id}/confirm",
    response_model=AgentReply,
    summary="The customer pressed Confirm",
)
def confirm(
    conversation_id: str,
    body: TokenIn,
    request: Request,
    db: Session = Depends(get_db),
    agent: SophiAgent = Depends(get_agent),
):
    return answer_confirmation(conversation_id, body.token, request, db, agent.confirm_action)


@router.post(
    "/conversations/{conversation_id}/cancel",
    response_model=AgentReply,
    summary="The customer pressed Cancel",
)
def cancel(
    conversation_id: str,
    body: TokenIn,
    request: Request,
    db: Session = Depends(get_db),
    agent: SophiAgent = Depends(get_agent),
):
    return answer_confirmation(conversation_id, body.token, request, db, agent.cancel_action)


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[MessageOut],
    summary="The customer's view of the conversation (for polling: pass the last id seen)",
)
def get_messages(conversation_id: str, after_id: int = 0, db: Session = Depends(get_db)):
    conversation = conversation_or_404(db, conversation_id)
    language = db.get(Customer, conversation.customer_id).language
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation_id, ChatMessage.id > after_id)
        .order_by(ChatMessage.id)
    )
    return message_view(rows, language)
