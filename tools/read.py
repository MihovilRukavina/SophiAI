"""Read-only sophiAI tools: they look facts up and never change the database.

They return facts (for example ratio_to_usual) and leave policy decisions (for example
goodwill credit eligibility) to the agent, which reads the policy documents.
"""

from datetime import date, datetime
from typing import Literal

import yaml
from pydantic import Field
from sqlalchemy import select

from app.config import DATA_DIR
from app.models import Bill, Customer, Outage, Plan
from tools.context import ToolContext, ToolInput, active_subscription, error


class NoArgs(ToolInput):
    pass


class ListPlansArgs(ToolInput):
    plan_type: Literal["prepaid", "postpaid"] | None = Field(
        default=None, description="Only list plans of this type. Leave out to list every plan."
    )


class BillArgs(ToolInput):
    month: str | None = Field(
        default=None,
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        description="Billing month as YYYY-MM, e.g. 2026-11. Leave out for the latest bill.",
    )


class OutageArgs(ToolInput):
    city: str | None = Field(
        default=None,
        max_length=100,
        description="City to check. Leave out to check the customer's own city.",
    )


def iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value else None


def plan_dict(plan: Plan) -> dict:
    return {column.name: getattr(plan, column.name) for column in Plan.__table__.columns}


def remaining_months(today: date, end: date | None) -> int:
    """Whole months from today until the contract end date (contracts-policy.md §2.2)."""
    if end is None:
        return 0
    months = (end.year - today.year) * 12 + end.month - today.month
    if end.day < today.day:
        months -= 1  # the last month has not fully started yet
    return max(months, 0)


def get_customer(ctx: ToolContext, args: NoArgs) -> dict:
    customer = ctx.session.get(Customer, ctx.customer_id)
    return {
        "ok": True,
        "account_number": customer.account_number,
        "name": customer.name,
        "city": customer.city,
        "language": customer.language,
        "phone": customer.phone,
    }


def get_current_plan(ctx: ToolContext, args: NoArgs) -> dict:
    sub = active_subscription(ctx)
    if sub is None:
        return error("no_active_plan", "This customer has no active plan.")
    plan = ctx.session.get(Plan, sub.plan_id)
    months = remaining_months(ctx.today, sub.contract_end_date)
    return {
        "ok": True,
        "plan": plan_dict(plan),
        "subscription_start": iso(sub.start_date),
        "contract_end_date": iso(sub.contract_end_date),
        "remaining_contract_months": months,
        # contracts-policy.md §2.1: remaining months x the plan's fee per remaining month.
        "early_termination_fee_eur": round(months * plan.early_termination_fee_eur, 2),
        "scheduled_change": {
            "new_plan_id": sub.scheduled_plan_id,
            "effective_date": iso(sub.scheduled_plan_from),
        }
        if sub.scheduled_plan_id
        else None,
    }


def list_plans(ctx: ToolContext, args: ListPlansArgs) -> dict:
    query = select(Plan)
    if args.plan_type:
        query = query.where(Plan.type == args.plan_type)
    return {
        "ok": True,
        "plans": [plan_dict(plan) for plan in ctx.session.scalars(query)],
        "addons": yaml.safe_load((DATA_DIR / "addons.yaml").read_text()),
    }


def get_bill_breakdown(ctx: ToolContext, args: BillArgs) -> dict:
    bills = ctx.session.scalars(
        select(Bill).where(Bill.customer_id == ctx.customer_id).order_by(Bill.month)
    ).all()
    if not bills:
        return error("not_found", "This customer has no bills yet.")
    bill = (
        bills[-1] if args.month is None else next((b for b in bills if b.month == args.month), None)
    )
    if bill is None:
        months = ", ".join(b.month for b in bills)
        return error("not_found", f"There is no bill for {args.month}. Bills exist for: {months}.")

    # billing-policy.md §4.2: "usual" = average of the previous bills, up to three months.
    previous = [b.total_eur for b in bills if b.month < bill.month][-3:]
    usual = round(sum(previous) / len(previous), 2) if previous else None
    return {
        "ok": True,
        "month": bill.month,
        "total_eur": bill.total_eur,
        "due_date": iso(bill.due_date),
        "paid": bill.paid,
        "items": [{"description": i.description, "amount_eur": i.amount_eur} for i in bill.items],
        "usual_amount_eur": usual,
        "ratio_to_usual": round(bill.total_eur / usual, 2) if usual else None,
    }


def check_outage(ctx: ToolContext, args: OutageArgs) -> dict:
    city = args.city or ctx.session.get(Customer, ctx.customer_id).city
    active = ctx.session.scalars(select(Outage).where(Outage.status == "active"))
    # casefold in Python, because SQLite's lower() ignores letters like Š and Ž.
    outage = next((o for o in active if o.city.casefold() == city.casefold()), None)
    if outage is None:
        return {"ok": True, "city": city, "active_outage": None}
    return {
        "ok": True,
        "city": city,
        "active_outage": {
            "description": outage.description,
            "started_at": iso(outage.started_at),
            "expected_fix_at": iso(outage.expected_fix_at),
        },
    }
