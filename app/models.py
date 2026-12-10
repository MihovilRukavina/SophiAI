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


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id"))
    start_date: Mapped[date]
    contract_end_date: Mapped[date | None]  # None = plan without a contract
    status: Mapped[str]  # "active"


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
    """Empty after seeding; sophiAI opens tickets in a later phase."""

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
