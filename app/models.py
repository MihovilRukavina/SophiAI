"""sophiAI database tables. All rows are mock data for AdriaTel, a fictional telecom."""

from datetime import date, datetime

from sqlalchemy import ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# shortcut: money is stored as float EUR rounded to cents; switch to integer cents
# before sophiAI ever moves real money.


class Base(DeclarativeBase):
    pass


class Plan(Base):
    """One row per entry in data/plans.yaml. None in data_gb/minutes/sms means unlimited."""

    __tablename__ = "plans"

    id: Mapped[str] = mapped_column(primary_key=True)  # e.g. "mobile-10"
    name: Mapped[str]
    type: Mapped[str]  # "prepaid" or "postpaid"
    monthly_price_eur: Mapped[float]
    data_gb: Mapped[int | None]
    minutes: Mapped[int | None]
    sms: Mapped[int | None]
    eu_roaming_gb: Mapped[int]
    contract_months: Mapped[int]  # 0 = no contract
    early_termination_fee_eur: Mapped[float]  # per remaining contract month


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_number: Mapped[str] = mapped_column(unique=True)  # e.g. "HR-48213"
    name: Mapped[str]
    phone: Mapped[str]
    city: Mapped[str]
    language: Mapped[str]  # "en" or "hr"
    notes: Mapped[str | None]  # e.g. "Uses an eSIM."

    subscriptions: Mapped[list["Subscription"]] = relationship()
    bills: Mapped[list["Bill"]] = relationship()
    appointments: Mapped[list["Appointment"]] = relationship()


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id"))
    start_date: Mapped[date]
    contract_end_date: Mapped[date | None]  # None = plan without a contract
    status: Mapped[str]  # "active"
    # A confirmed plan change waits here until it takes effect on the 1st of next month.
    # shortcut: nothing applies it on that date yet; add a daily job when billing is built.
    scheduled_plan_id: Mapped[str | None] = mapped_column(ForeignKey("plans.id"))
    scheduled_plan_from: Mapped[date | None]


class Bill(Base):
    __tablename__ = "bills"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    month: Mapped[str]  # "YYYY-MM"
    total_eur: Mapped[float]
    due_date: Mapped[date]
    paid: Mapped[bool]

    items: Mapped[list["BillItem"]] = relationship()


class BillItem(Base):
    __tablename__ = "bill_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("bills.id"))
    description: Mapped[str]
    amount_eur: Mapped[float]  # negative for discounts and credits


class Outage(Base):
    __tablename__ = "outages"

    id: Mapped[int] = mapped_column(primary_key=True)
    city: Mapped[str]
    description: Mapped[str]
    started_at: Mapped[datetime]
    expected_fix_at: Mapped[datetime | None]
    status: Mapped[str]  # "active" or "resolved"


class Ticket(Base):
    """Empty after seeding; sophiAI opens them with the open_ticket tool."""

    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    category: Mapped[str]
    description: Mapped[str]
    status: Mapped[str]
    created_at: Mapped[datetime]


class Handoff(Base):
    """Empty after seeding; sophiAI writes one when it hands a conversation to a human."""

    __tablename__ = "handoffs"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str]
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    reason: Mapped[str]
    summary: Mapped[str]
    status: Mapped[str]
    created_at: Mapped[datetime]


class Appointment(Base):
    """A technician visit booked by a human. sophiAI can only move one, never book one."""

    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id"))
    scheduled_date: Mapped[date]
    slot: Mapped[str]  # "morning" or "afternoon"
    status: Mapped[str]  # "scheduled", later "done" or "cancelled"


class PendingAction(Base):
    """One row per confirmation request from an action tool (see tools/confirmation.py)."""

    __tablename__ = "pending_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(unique=True)
    tool_name: Mapped[str]
    args_json: Mapped[str]  # the exact arguments the customer is asked to confirm
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    conversation_id: Mapped[str]  # the token only works in the conversation that created it
    expires_at: Mapped[datetime]
    used: Mapped[bool] = mapped_column(default=False)


class Conversation(Base):
    """One chat with one customer. status: "ai", "human" (handed off) or "closed"."""

    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(primary_key=True)  # random hex
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    status: Mapped[str]
    created_at: Mapped[datetime]


class ChatMessage(Base):
    """One message as Anthropic content blocks, so the history is replayed exactly."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"))
    # "user" (customer text, tool results), "assistant" (sophiAI), "human_agent" or "system"
    # (backend notes); agent.to_model_message turns the last two into user/assistant for the API.
    role: Mapped[str]
    content_json: Mapped[str]
    created_at: Mapped[datetime]


class TraceEvent(Base):
    """One step of a turn, for debugging and the human console (see agent/trace.py)."""

    __tablename__ = "trace_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"))
    turn: Mapped[int]
    step: Mapped[int]
    type: Mapped[str]  # "llm_call", "tool_call", "escalation", "confirmation" or "error"
    tool_name: Mapped[str | None]
    args_json: Mapped[str | None]
    result_summary: Mapped[str | None]  # truncated
    latency_ms: Mapped[int | None]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    estimated_cost_eur: Mapped[float | None]
    model: Mapped[str]
    prompt_version: Mapped[str]
    created_at: Mapped[datetime]
