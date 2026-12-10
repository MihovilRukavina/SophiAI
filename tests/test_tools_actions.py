from datetime import date, timedelta

from sqlalchemy import select

from app.models import Appointment, Handoff, Subscription, Ticket
from tools.registry import execute_tool

UPGRADE = {"new_plan_id": "mobile-50"}
TICKET = {"category": "technical", "description": "No mobile data in Split since this morning."}


def rows(session):
    """Every table an action tool may change, read straight from the database."""
    tables = (Subscription, Ticket, Appointment, Handoff)
    return [session.execute(select(model.__table__)).all() for model in tables]


def step1(tool, args, ctx):
    result = execute_tool(tool, args, ctx)
    assert result["status"] == "confirmation_required", result
    return result["confirmation_token"]


def step2(tool, args, token, ctx):
    return execute_tool(tool, {**args, "confirmation_token": token}, ctx)


# change_plan


def test_mobile_5_to_mobile_50_in_two_steps(ctx_for, session):
    ctx = ctx_for("Tomislav R.")
    before = rows(session)
    first = execute_tool("change_plan", UPGRADE, ctx)
    assert "Mobile 5 (10.00 EUR/month) to Mobile 50 (25.00 EUR/month)" in first["summary"]
    assert rows(session) == before  # step 1 changes nothing

    done = step2("change_plan", UPGRADE, first["confirmation_token"], ctx)
    assert done["ok"] and done["status"] == "done" and done["reference"].startswith("ADT-")
    assert done["effective_date"] == "2027-01-01"
    sub = session.scalars(select(Subscription).where(Subscription.customer_id == ctx.customer_id))
    sub = sub.one()
    # The current plan stays until the change takes effect on 1 January.
    assert (sub.plan_id, sub.scheduled_plan_id, sub.scheduled_plan_from) == (
        "mobile-5", "mobile-50", date(2027, 1, 1),
    )  # fmt: skip


def test_upgrade_during_a_contract_warns_that_the_contract_stays(ctx_for):
    summary = execute_tool("change_plan", UPGRADE, ctx_for("Marko K."))["summary"]
    assert "contract and its early termination fee still apply until 2027-04-02" in summary


def test_downgrade_same_plan_and_unknown_plan_are_refused(ctx_for, session):
    before = rows(session)
    cases = [
        ("Ivan M.", "mobile-5", "requires_human"),  # Mobile 50 -> Mobile 5 is a downgrade
        ("Tomislav R.", "mobile-unlimited", "requires_human"),  # has a contract
        ("Tomislav R.", "mobile-5", "same_plan"),
        ("Tomislav R.", "mobile-99", "invalid_plan"),
    ]
    for name, plan_id, code in cases:
        result = execute_tool("change_plan", {"new_plan_id": plan_id}, ctx_for(name))
        assert (result["ok"], result["error_code"]) == (False, code), plan_id
    assert rows(session) == before


# Confirmation safety: every refused step 2 must leave the data exactly as it was.


def test_made_up_token_is_refused(ctx_for, session):
    ctx = ctx_for("Tomislav R.")
    step1("change_plan", UPGRADE, ctx)
    before = rows(session)
    assert step2("change_plan", UPGRADE, "made-up", ctx)["error_code"] == "invalid_token"
    assert rows(session) == before


def test_expired_token_is_refused(ctx_for, session):
    ctx = ctx_for("Tomislav R.")
    token = step1("change_plan", UPGRADE, ctx)
    later = ctx.now() + timedelta(minutes=10)
    ctx.now = lambda: later
    before = rows(session)
    assert step2("change_plan", UPGRADE, token, ctx)["error_code"] == "token_expired"
    assert rows(session) == before


def test_token_works_only_once(ctx_for, session):
    ctx = ctx_for("Ivan M.")
    token = step1("open_ticket", TICKET, ctx)
    assert step2("open_ticket", TICKET, token, ctx)["status"] == "done"
    before = rows(session)
    assert step2("open_ticket", TICKET, token, ctx)["error_code"] == "token_used"
    assert rows(session) == before


def test_token_of_another_customer_is_refused(ctx_for, session):
    token = step1("change_plan", UPGRADE, ctx_for("Tomislav R."))
    before = rows(session)
    # Marko could make this upgrade himself, so only the token binding stops it.
    result = step2("change_plan", UPGRADE, token, ctx_for("Marko K."))
    assert result["error_code"] == "invalid_token"
    assert rows(session) == before


def test_token_of_another_tool_is_refused(ctx_for, session):
    ctx = ctx_for("Goran T.")
    token = step1("open_ticket", TICKET, ctx)
    before = rows(session)
    move = {"new_date": "2026-12-17", "new_slot": "afternoon"}
    assert step2("reschedule_technician", move, token, ctx)["error_code"] == "invalid_token"
    assert rows(session) == before


def test_same_token_with_different_arguments_is_refused(ctx_for, session):
    ctx = ctx_for("Goran T.")
    token = step1("reschedule_technician", {"new_date": "2026-12-17", "new_slot": "morning"}, ctx)
    before = rows(session)
    tampered = {"new_date": "2026-12-18", "new_slot": "morning"}
    assert step2("reschedule_technician", tampered, token, ctx)["error_code"] == (
        "arguments_changed"
    )
    assert rows(session) == before


# reschedule_technician


def test_goran_moves_his_visit_to_a_valid_weekday(ctx_for, session):
    ctx = ctx_for("Goran T.")
    move = {"new_date": "2026-12-17", "new_slot": "afternoon"}
    before = rows(session)
    token = step1("reschedule_technician", move, ctx)
    assert rows(session) == before
    assert step2("reschedule_technician", move, token, ctx)["status"] == "done"
    visit = session.scalars(select(Appointment)).one()
    assert (visit.scheduled_date, visit.slot) == (date(2026, 12, 17), "afternoon")


def test_reschedule_date_rules(ctx_for, session):
    ctx = ctx_for("Goran T.")
    before = rows(session)
    # Saturday, today, 18 days ahead
    for day in ("2026-12-12", "2026-12-10", "2026-12-28"):
        result = execute_tool(
            "reschedule_technician", {"new_date": day, "new_slot": "morning"}, ctx
        )
        assert result["error_code"] == "invalid_date", day
    assert rows(session) == before
    last_day = {"new_date": "2026-12-24", "new_slot": "morning"}  # exactly 14 days ahead
    assert execute_tool("reschedule_technician", last_day, ctx)["ok"]


def test_customer_without_a_visit_cannot_reschedule(ctx_for):
    move = {"new_date": "2026-12-17", "new_slot": "morning"}
    result = execute_tool("reschedule_technician", move, ctx_for("Marko K."))
    assert result["error_code"] == "no_appointment"


# open_ticket


def test_ticket_is_created_only_after_step_2(ctx_for, session):
    ctx = ctx_for("Ivan M.")
    token = step1("open_ticket", TICKET, ctx)
    assert session.scalars(select(Ticket)).all() == []
    done = step2("open_ticket", TICKET, token, ctx)
    ticket = session.scalars(select(Ticket)).one()
    assert (done["ticket_id"], ticket.status, ticket.customer_id) == (
        ticket.id,
        "open",
        ctx.customer_id,
    )


def test_too_long_ticket_description_is_refused(ctx_for, session):
    result = execute_tool("open_ticket", {**TICKET, "description": "x" * 501}, ctx_for("Ivan M."))
    assert result["error_code"] == "invalid_arguments"
