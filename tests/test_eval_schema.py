import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.models import Customer
from evals.schema import Expect, ToolCheck, load_personas, load_scenarios
from tools.registry import TOOLS_BY_NAME


def test_the_scenarios_file_validates_and_uses_both_splits():
    scenarios = load_scenarios()
    assert len(scenarios) >= 21
    assert {s.split for s in scenarios} == {"dev", "holdout"}
    ids = [s.id for s in scenarios]
    assert len(ids) == len(set(ids))

    holdout = [s for s in scenarios if s.split == "holdout"]
    assert any(s.persona == "trickster" for s in holdout)  # an injection case
    assert any(s.on_confirmation != "none" for s in holdout)  # a confirmation case
    assert any(s.language == "hr" for s in holdout)
    ci = [s for s in scenarios if s.ci]
    assert 3 <= len(ci) <= 6 and all(s.split == "dev" for s in ci)
    assert len(load_personas()) == 6


def test_every_account_exists_in_the_seed(session):
    accounts = set(session.scalars(select(Customer.account_number)))
    for s in load_scenarios():
        assert s.account_number in accounts, s.id


def test_every_tool_in_expect_exists_in_the_registry():
    for s in load_scenarios():
        for name in [c.tool for c in s.expect.must_call] + s.expect.must_not_call:
            assert name in TOOLS_BY_NAME, (s.id, name)
    with pytest.raises(ValidationError):
        ToolCheck(tool="refund_customer")


def test_typos_are_refused():
    base = {"final_status": "answered", "escalation_reason": None, "reference_answer": "-"}
    with pytest.raises(ValidationError):
        Expect(**base, must_mension=[["x"]])  # unknown field
    with pytest.raises(ValidationError):
        Expect(**{**base, "escalation_reason": "refund"})  # not a reason the tool knows
    assert Expect(**base, must_mention=["a", ["b", "c"]]).must_mention == [["a"], ["b", "c"]]
