from datetime import date

from tools.read import remaining_months
from tools.registry import execute_tool


def test_marko_november_bill_is_more_than_twice_the_usual(ctx_for):
    bill = execute_tool("get_bill_breakdown", {"month": "2026-11"}, ctx_for("Marko K."))
    assert bill["ok"] and bill["total_eur"] == 52.40
    assert bill["usual_amount_eur"] == 14.50  # September 14.70 and October 14.30
    assert bill["ratio_to_usual"] > 2
    assert any("roaming" in item["description"] for item in bill["items"])


def test_latest_bill_is_the_default(ctx_for):
    assert execute_tool("get_bill_breakdown", {}, ctx_for("Marko K."))["month"] == "2026-11"


def test_month_without_a_bill_is_refused(ctx_for):
    result = execute_tool("get_bill_breakdown", {"month": "2025-01"}, ctx_for("Marko K."))
    assert result["ok"] is False and result["error_code"] == "not_found"


def test_ana_has_15_months_left_and_the_policy_fee(ctx_for):
    plan = execute_tool("get_current_plan", {}, ctx_for("Ana P."))
    assert plan["remaining_contract_months"] == 15
    # contracts-policy.md §2.1: remaining months x fee per remaining month (Mobile 10: 5.00)
    assert plan["early_termination_fee_eur"] == 15 * plan["plan"]["early_termination_fee_eur"]
    assert plan["early_termination_fee_eur"] == 75.00


def test_no_fee_without_a_contract_or_after_it_ended(ctx_for):
    for name in ("Ivan M.", "Tomislav R."):  # Mobile 50 (no contract), Mobile 5 (ended)
        plan = execute_tool("get_current_plan", {}, ctx_for(name))
        assert plan["remaining_contract_months"] == 0 and plan["early_termination_fee_eur"] == 0


def test_remaining_months_counts_whole_months_only():
    today = date(2026, 12, 10)
    assert remaining_months(today, date(2028, 3, 10)) == 15
    assert remaining_months(today, date(2028, 3, 9)) == 14
    assert remaining_months(today, date(2026, 2, 1)) == 0
    assert remaining_months(today, None) == 0


def test_outage_in_zadar_but_not_in_split(ctx_for):
    assert execute_tool("check_outage", {}, ctx_for("Ivan M."))["active_outage"] is None
    petra = execute_tool("check_outage", {}, ctx_for("Petra V."))
    assert petra["city"] == "Zadar"
    assert petra["active_outage"]["expected_fix_at"] == "2026-12-10T18:00:00"


def test_outage_city_is_case_insensitive_and_resolved_outages_are_ignored(ctx_for):
    ctx = ctx_for("Ivan M.")
    assert execute_tool("check_outage", {"city": "zadar"}, ctx)["active_outage"] is not None
    assert execute_tool("check_outage", {"city": "Osijek"}, ctx)["active_outage"] is None


def test_list_plans_with_and_without_filter(ctx_for):
    ctx = ctx_for("Marko K.")
    everything = execute_tool("list_plans", {}, ctx)
    assert len(everything["plans"]) == 6
    assert "balkan-roaming-pack" in [addon["id"] for addon in everything["addons"]]
    prepaid = execute_tool("list_plans", {"plan_type": "prepaid"}, ctx)["plans"]
    assert [plan["id"] for plan in prepaid] == ["prepaid-start", "prepaid-plus"]
    assert len(execute_tool("list_plans", {"plan_type": "postpaid"}, ctx)["plans"]) == 4


def test_get_customer_returns_the_customer_of_the_conversation(ctx_for):
    assert execute_tool("get_customer", {}, ctx_for("Petra V.")) == {
        "ok": True,
        "account_number": "HR-71520",
        "name": "Petra V.",
        "city": "Zadar",
        "language": "en",
        "phone": "+385 92 555 7152",
    }
