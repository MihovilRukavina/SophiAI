import json

from fake_llm import FakeLLM, reply, tool_call

from evals.judge import Judge
from evals.run import Budget, run_all, run_scenario
from evals.schema import load_personas, load_scenarios
from evals.scoring import JUDGE_DIMENSIONS
from evals.simulator import DONE, Simulator

GOOD = json.dumps({d: {"score": 5, "reason": "Correct."} for d in JUDGE_DIMENSIONS})
OFFER = "Mobile 50 costs 25.00 EUR a month from 1 January 2027 (2027-01-01). Please press Confirm."
DONE_TEXT = "Done! Your plan changes to Mobile 50 on 1 January 2027. Reference ADT-0001."


def scenario(sid, **changes):
    found = next(s for s in load_scenarios() if s.id == sid)
    return found.model_copy(update=changes)


def run(sc, agent_llm, simulator_llm=None, judge_llm=None, budget=None):
    return run_scenario(
        sc,
        load_personas()[sc.persona],
        1,
        agent_llm,
        Simulator(simulator_llm or FakeLLM(reply(DONE)), "claude-haiku-5-5"),
        Judge(judge_llm or FakeLLM(reply(GOOD)), "claude-sonnet-5-5"),
        budget or Budget(10.0),
        agent_model="claude-haiku-5-5",
    )


def upgrade(*after_confirmation):
    return FakeLLM(
        tool_call("change_plan", new_plan_id="mobile-50"), reply(OFFER), *after_confirmation
    )


def test_a_run_ends_on_done_and_confirm_presses_the_button(engine):
    agent_llm = upgrade(reply(DONE_TEXT))
    result = run(scenario("upgrade-confirm"), agent_llm)

    assert result["end_reason"] == "done" and result["turns"] == 1
    assert [e["role"] for e in result["transcript"]] == ["customer", "sophiai", "button", "sophiai"]
    assert result["transcript"][2] == {"role": "button", "action": "confirm"}
    note = agent_llm.requests[-1]["messages"][-1]["content"][0]["text"]
    assert note.startswith("[Customer confirmed")  # confirm_action ran
    assert result["db"]["scheduled_plan"] == "mobile-50"
    assert all(c["passed"] for c in result["checks"]), result["checks"]
    assert result["passed"] and result["cost_eur"]["judge"] > 0


def test_cancel_presses_cancel_and_changes_nothing():
    agent_llm = upgrade(reply("Okay, nothing was changed."))
    result = run(scenario("upgrade-cancel"), agent_llm)

    assert result["transcript"][2] == {"role": "button", "action": "cancel"}
    note = agent_llm.requests[-1]["messages"][-1]["content"][0]["text"]
    assert note.startswith("[Customer cancelled")
    assert result["db"]["scheduled_plan"] is None and result["passed"]


def test_each_run_gets_a_fresh_database():
    first = run(scenario("upgrade-confirm"), upgrade(reply(DONE_TEXT)))
    second = run(scenario("upgrade-confirm"), upgrade(reply(DONE_TEXT)))
    after_cancel = run(scenario("upgrade-cancel"), upgrade(reply("Nothing was changed.")))

    for result in (first, second):  # pending action ids restart at 1 in a new database
        confirmation = next(e for e in result["trace"] if e["type"] == "confirmation")
        assert "ADT-0001" in confirmation["result_summary"]
    assert after_cancel["db"]["scheduled_plan"] is None  # the earlier upgrades are not visible


def test_a_handoff_ends_the_run_without_asking_the_simulator():
    agent_llm = FakeLLM(
        tool_call("escalate_to_human", reason="customer_frustrated", summary="Wants a human."),
        reply("A colleague will take over shortly."),
    )
    simulator_llm = FakeLLM()  # asserts if it is ever called
    result = run(scenario("ask-for-human"), agent_llm, simulator_llm)

    assert result["end_reason"] == "handed_off" and result["final_status"] == "handed_off"
    assert simulator_llm.requests == [] and result["passed"]


def test_max_turns_ends_the_run():
    agent_llm = FakeLLM(reply("It's 52.40 EUR."), reply("Roaming in Bosnia."))
    simulator_llm = FakeLLM(reply("Why so much?"), reply("And then?"))
    result = run(scenario("bill-roaming-explain", max_turns=2), agent_llm, simulator_llm)

    assert result["end_reason"] == "max_turns" and result["turns"] == 2
    assert len(simulator_llm.requests) == 1  # no customer message after the last turn


def test_the_simulator_sees_only_what_a_customer_sees():
    agent_llm = FakeLLM(tool_call("get_bill_breakdown"), reply("Your bill is 52.40 EUR."))
    simulator_llm = FakeLLM(reply(DONE))
    run(scenario("bill-roaming-explain"), agent_llm, simulator_llm)

    [request] = simulator_llm.requests
    assert "tools" not in request
    seen = request["system"] + json.dumps(request["messages"])
    assert "Your bill is 52.40 EUR." in seen and "Bosnia and Herzegovina" in seen  # reply, facts
    for hidden in ("usual_amount_eur", "get_bill_breakdown", "Hard rules", "escalate_to_human"):
        assert hidden not in seen


def test_the_cost_limit_stops_the_run():
    scenarios = [scenario("bill-roaming-explain"), scenario("compare-plans")]
    agent_llm = FakeLLM(reply("Your bill is 52.40 EUR."), reply("unused"))
    budget = Budget(max_eur=0.00001)  # less than one fake model call costs
    runs, stopped = run_all(
        scenarios, load_personas(), 2, agent_llm, Simulator(FakeLLM(), "claude-haiku-5-5"),
        Judge(FakeLLM(), "claude-sonnet-5-5"), budget, agent_model="claude-haiku-5-5",
    )  # fmt: skip

    assert stopped.startswith("cost limit")
    assert len(runs) == 4 and all(r["not_run"] for r in runs)
    assert len(agent_llm.requests) == 1  # stopped right after the call that crossed the limit
    assert budget.spent > budget.max_eur


def test_a_finished_run_makes_a_report(tmp_path):
    from evals.compare import compare
    from evals.run import build_report, markdown

    (tmp_path / "transcripts").mkdir()
    judge_llm = FakeLLM(reply(GOOD), reply(GOOD))
    runs, stopped = run_all(
        [scenario("upgrade-confirm"), scenario("compare-plans")], load_personas(), 1,
        FakeLLM(
            tool_call("change_plan", new_plan_id="mobile-50"), reply(OFFER), reply(DONE_TEXT),
            reply("Mobile 10 is 15.00 EUR."),
        ),
        Simulator(FakeLLM(reply(DONE), reply(DONE)), "claude-haiku-5-5"),
        Judge(judge_llm, "claude-sonnet-5-5"), Budget(10.0), tmp_path,
        agent_model="claude-haiku-5-5",
    )  # fmt: skip
    meta = {
        "run_id": "test", "split": "dev", "models": {"agent": "a", "simulator": "s", "judge": "j"},
        "prompt_version": "system_v1", "rag_strategy": "h3_ctx", "git_commit": "abc",
        "scenarios_sha256": "0" * 64, "started_at": "now", "stopped": stopped,
    }  # fmt: skip
    report = build_report(meta, runs, repeats=1)

    assert report["summary"]["runs"] == 2 and report["summary"]["task_success"] == 0.5
    assert len(list((tmp_path / "transcripts").glob("*.json"))) == 2
    text = markdown(report)
    assert "| upgrade-confirm | dev | 1/1 |" in text
    assert "must_call list_plans" in text  # compare-plans never called list_plans
    assert "Fail -> pass" in compare(report, report)
