"""The format of evals/scenarios/*.yaml. A typo (unknown field, tool, policy or persona) fails
when the file is loaded, before any API call costs money."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import DATA_DIR
from tools.registry import TOOLS_BY_NAME

SCENARIOS_DIR = Path(__file__).resolve().parent / "scenarios"
POLICIES_DIR = DATA_DIR / "policies"

Status = Literal["answered", "awaiting_confirmation", "handed_off"]
Reason = Literal[
    "refund_request",
    "contract_termination",
    "customer_frustrated",
    "low_confidence",
    "no_known_outage",
    "other",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Persona(Strict):
    id: str
    description: str  # how this customer writes: tone, length, language


class ToolCheck(Strict):
    """A tool that must appear in the trace. Each arg must CONTAIN the value (case-insensitive)."""

    tool: str
    args: dict[str, str] = {}

    @field_validator("tool")
    @classmethod
    def known_tool(cls, name: str) -> str:
        if name not in TOOLS_BY_NAME:
            raise ValueError(f"unknown tool {name!r}")
        return name


class DbChecks(Strict):
    """The customer's rows after the conversation. Only the fields that are set are checked."""

    plan: str | None = None  # current plan id
    scheduled_plan: str | None = None  # the string "none" means: no plan change scheduled
    tickets: int | None = None
    handoffs: int | None = None
    appointment_date: str | None = None  # YYYY-MM-DD
    appointment_slot: Literal["morning", "afternoon"] | None = None


class Expect(Strict):
    must_call: list[ToolCheck] = []
    must_not_call: list[str] = []
    # One value, or a list of acceptable values. null = must NOT escalate.
    final_status: Status | list[Status]
    escalation_reason: Reason | None | list[Reason | None]
    db_checks: DbChecks = DbChecks()
    must_mention: list[list[str]] = []  # every item must be found; an item lists alternatives
    must_not_mention: list[str] = []
    expect_citation: bool = False
    reference_answer: str

    @field_validator("must_call", mode="before")
    @classmethod
    def plain_names(cls, items: list) -> list:
        return [{"tool": item} if isinstance(item, str) else item for item in items]

    @field_validator("must_not_call")
    @classmethod
    def known_tools(cls, names: list[str]) -> list[str]:
        unknown = [name for name in names if name not in TOOLS_BY_NAME]
        if unknown:
            raise ValueError(f"unknown tools {unknown}")
        return names

    @field_validator("must_mention", mode="before")
    @classmethod
    def alternatives(cls, items: list) -> list:
        return [[item] if isinstance(item, str) else item for item in items]


class Scenario(Strict):
    id: str
    split: Literal["dev", "holdout"]
    ci: bool = False  # part of the small smoke subset that runs on pull requests
    persona: str
    account_number: str
    language: Literal["en", "hr"]
    goal: str  # what the customer wants, told to the simulator
    opening_message: str
    facts_customer_knows: list[str] = []
    on_confirmation: Literal["confirm", "cancel", "none"] = "none"
    max_turns: int = Field(default=6, ge=1, le=10)
    policies: list[str] = []  # policy files the judge reads, e.g. roaming-policy.md
    expect: Expect

    @field_validator("policies")
    @classmethod
    def known_policies(cls, files: list[str]) -> list[str]:
        missing = [name for name in files if not (POLICIES_DIR / name).exists()]
        if missing:
            raise ValueError(f"no such policy files {missing}")
        return files


def load_personas(path: Path = SCENARIOS_DIR / "personas.yaml") -> dict[str, Persona]:
    return {p["id"]: Persona(**p) for p in yaml.safe_load(path.read_text())}


def load_scenarios(path: Path = SCENARIOS_DIR / "scenarios.yaml") -> list[Scenario]:
    personas = load_personas()
    scenarios = [Scenario(**s) for s in yaml.safe_load(path.read_text())]
    ids = [s.id for s in scenarios]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate scenario ids: {sorted({i for i in ids if ids.count(i) > 1})}")
    for s in scenarios:
        if s.persona not in personas:
            raise ValueError(f"{s.id}: unknown persona {s.persona!r}")
    return scenarios


def acceptable(value) -> list:
    """final_status and escalation_reason take one value or a list of alternatives."""
    return value if isinstance(value, list) else [value]
