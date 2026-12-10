"""sophiAI action tools. They change data, so every one goes through two_step()."""

from datetime import date, timedelta
from typing import Literal

from pydantic import Field
from sqlalchemy import select

from app.models import Appointment, Plan, Ticket
from tools.confirmation import ActionInput, two_step
from tools.context import ToolContext, active_subscription, error

HUMAN_ONLY = "A human agent must handle this. Offer to hand the conversation over."


class ChangePlanArgs(ActionInput):
    new_plan_id: str = Field(
        max_length=50, description="id of the plan to move to, from list_plans, e.g. mobile-50."
    )


class RescheduleArgs(ActionInput):
    new_date: date = Field(description="New visit date, YYYY-MM-DD. Must be a weekday.")
    new_slot: Literal["morning", "afternoon"]


class TicketArgs(ActionInput):
    category: Literal["billing", "technical", "sim_esim", "contract", "other"]
    description: str = Field(
        min_length=1,
        max_length=500,
        description="City, symptoms, when it started and the steps already tried.",
    )


def change_plan(ctx: ToolContext, args: ChangePlanArgs) -> dict:
    new = ctx.session.get(Plan, args.new_plan_id)
    if new is None:
        return error("invalid_plan", f"There is no plan '{args.new_plan_id}'. See list_plans.")
    sub = active_subscription(ctx)
    if sub is None:
        return error("requires_human", "This customer has no active plan. " + HUMAN_ONLY)
    current = ctx.session.get(Plan, sub.plan_id)
    if new.id == current.id:
        return error("same_plan", f"The customer is already on {current.name}.")
    # contracts-policy.md §4.1: only upgrades (higher price) to a plan without a contract.
    if new.monthly_price_eur <= current.monthly_price_eur or new.contract_months:
        return error(
            "requires_human",
            f"{current.name} to {new.name} is not an upgrade to a plan without a contract. "
            + HUMAN_ONLY,
        )
    # The 1st of next month; month % 12 + 1 turns December into January of the next year.
    effective = date(ctx.today.year + ctx.today.month // 12, ctx.today.month % 12 + 1, 1)

    summary = (
        f"Change the plan from {current.name} ({current.monthly_price_eur:.2f} EUR/month) to "
        f"{new.name} ({new.monthly_price_eur:.2f} EUR/month), starting {effective}."
    )
    if sub.contract_end_date and sub.contract_end_date > ctx.today:  # contracts-policy §4.2
        summary += (
            f" The current contract and its early termination fee still apply until "
            f"{sub.contract_end_date}."
        )

    def execute() -> dict:
        sub.scheduled_plan_id = new.id
        sub.scheduled_plan_from = effective
        return {"new_plan": new.name, "effective_date": effective.isoformat()}

    return two_step(ctx, "change_plan", args, summary, execute)


def reschedule_technician(ctx: ToolContext, args: RescheduleArgs) -> dict:
    appointment = ctx.session.scalars(
        select(Appointment).where(
            Appointment.customer_id == ctx.customer_id, Appointment.status == "scheduled"
        )
    ).first()
    if appointment is None:
        return error("no_appointment", "This customer has no scheduled technician visit.")
    days_ahead = (args.new_date - ctx.today).days
    if args.new_date.weekday() >= 5 or not 1 <= days_ahead <= 14:
        first, last = ctx.today + timedelta(days=1), ctx.today + timedelta(days=14)
        return error("invalid_date", f"The new date must be a weekday from {first} to {last}.")

    summary = (
        f"Move the technician visit from {appointment.scheduled_date:%A %Y-%m-%d} "
        f"({appointment.slot}) to {args.new_date:%A %Y-%m-%d} ({args.new_slot})."
    )

    def execute() -> dict:
        appointment.scheduled_date = args.new_date
        appointment.slot = args.new_slot
        return {"new_date": args.new_date.isoformat(), "new_slot": args.new_slot}

    return two_step(ctx, "reschedule_technician", args, summary, execute)


def open_ticket(ctx: ToolContext, args: TicketArgs) -> dict:
    summary = f"Open a {args.category} support ticket: {args.description}"

    def execute() -> dict:
        ticket = Ticket(
            customer_id=ctx.customer_id,
            category=args.category,
            description=args.description,
            status="open",
            created_at=ctx.now(),
        )
        ctx.session.add(ticket)
        ctx.session.flush()  # gives the ticket its id
        return {"ticket_id": ticket.id}

    return two_step(ctx, "open_ticket", args, summary, execute)
