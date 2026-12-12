"""Request and response bodies of the sophiAI API. Agent replies use agent.agent.AgentReply."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


# Customer API


class DemoCustomer(BaseModel):
    account_number: str
    name: str
    city: str
    hint: str  # what to try with this customer


class NewConversation(BaseModel):
    account_number: str = Field(max_length=20, examples=["HR-48213"])


class ConversationCreated(BaseModel):
    conversation_id: str


class MessageIn(BaseModel):
    text: Text


class TokenIn(BaseModel):
    token: str = Field(max_length=100)


class MessageOut(BaseModel):
    """One chat bubble. Never tool results, tokens, traces or the internal text of notes."""

    id: int
    sender: Literal["customer", "sophiai", "human_agent", "system"]
    text: str
    created_at: datetime
    tools: list[str] = []  # names of the tools sophiAI used for this message


# Console API


class Stats(BaseModel):
    conversations_today: int  # today's conversations in which the customer wrote something
    resolved_by_ai_pct: float | None  # of those, the share never handed off; None if there are 0
    waiting_for_human: int


class QueueItem(BaseModel):
    handoff_id: int
    conversation_id: str
    customer_name: str | None
    reason: str
    preview: str  # the customer's last message, shortened
    waiting_seconds: int


class CustomerInfo(BaseModel):
    name: str
    account_number: str
    plan: str | None
    city: str


class HandoffOut(BaseModel):
    id: int
    reason: str
    status: str
    created_at: datetime
    summary: str
    parts: dict[str, str]  # Issue / Cause found / Customer wants / Relevant policy ("" if missing)


class ConversationDetail(BaseModel):
    status: str
    customer: CustomerInfo
    messages: list[MessageOut]
    handoff: HandoffOut | None  # the latest one
    trace: list[dict]  # rows from agent.trace.load_trace


class StatusOut(BaseModel):
    status: str  # the conversation's status after the action
