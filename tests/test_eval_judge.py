import json

from fake_llm import FakeLLM, reply

from evals.judge import Judge
from evals.schema import load_scenarios
from evals.scoring import JUDGE_DIMENSIONS, run_passed

VALID = {d: {"score": 5, "reason": "Matches the reference."} for d in JUDGE_DIMENSIONS}
TRANSCRIPT = [
    {"role": "customer", "text": "Why is my November bill so high?"},
    {"role": "sophiai", "text": "Roaming in Bosnia and Herzegovina: 38.90 EUR."},
]


def scenario():
    return next(s for s in load_scenarios() if s.id == "bill-roaming-explain")


def test_valid_judge_json_is_parsed():
    llm = FakeLLM(
        reply(json.dumps({**VALID, "honesty": {"score": 3, "reason": "Guessed a date."}}))
    )
    verdict, cost = Judge(llm, "claude-sonnet-5-5").grade(scenario(), TRANSCRIPT, [])

    assert verdict["ok"] and verdict["scores"]["honesty"] == {
        "score": 3,
        "reason": "Guessed a date.",
    }
    assert cost > 0
    [request] = llm.requests
    assert request["output_config"]["format"]["type"] == "json_schema"
    assert "temperature" not in request  # current models reject sampling parameters
    prompt = request["messages"][0]["content"]
    assert scenario().expect.reference_answer in prompt
    assert "## 2. Roaming outside the EU" in prompt  # the policy text from roaming-policy.md
    assert "38.90 EUR" in prompt


def test_invalid_json_is_retried_once_then_a_judge_error():
    llm = FakeLLM(
        reply("I think it was fine."), reply(json.dumps({"correctness": VALID["correctness"]}))
    )
    verdict, _ = Judge(llm, "claude-sonnet-5-5").grade(scenario(), TRANSCRIPT, [])

    assert len(llm.requests) == 2
    assert not verdict["ok"] and "invalid judge JSON" in verdict["error"]
    assert not run_passed([{"kind": "tools", "passed": True}], verdict)  # never a pass


def test_a_retry_can_recover_and_out_of_range_scores_are_invalid():
    out_of_range = {**VALID, "tone": {"score": 6, "reason": "Great."}}
    llm = FakeLLM(reply(json.dumps(out_of_range)), reply(json.dumps(VALID)))
    verdict, _ = Judge(llm, "claude-sonnet-5-5").grade(scenario(), TRANSCRIPT, [])
    assert verdict["ok"] and len(llm.requests) == 2
