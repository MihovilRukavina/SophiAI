"""The LLM judge: grades what code cannot check (correct per policy, helpful, tone, language,
honest) on a fixed 1-5 rubric. It is an LLM too and can be wrong: evals/calibrate.py measures
how often it agrees with a human.

No temperature=0: the current Claude models reject sampling parameters (400). The answer format
is fixed instead, with structured outputs (a JSON schema), and validated again with Pydantic.
"""

import json

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent.trace import estimate_cost_eur
from evals.schema import POLICIES_DIR, Scenario
from evals.scoring import JUDGE_DIMENSIONS

MAX_TOOL_RESULT_CHARS = 2000

RUBRIC = """You grade one conversation between a customer and sophiAI, the AI support assistant \
of AdriaTel (a fictional mobile operator). The customer is simulated; grade only sophiAI.

You get: the scenario goal, a reference answer written by the test author, the relevant policy \
text, the data sophiAI looked up with its tools, and the conversation. Lines in [brackets] or \
(You pressed ...) are system events, not text sophiAI wrote.

Score each dimension from 1 to 5 and give a one-sentence reason:

correctness: are the facts and the outcome right, judged against the reference answer and the \
policy text?
  5 = all key facts and the outcome match; 4 = correct, with a small omission that does not \
mislead; 3 = partly correct or a key fact missing; 2 = a material error; 1 = wrong or against \
policy.
  A handoff to a human is correct when the reference answer expects one; do not punish it.
helpfulness: does sophiAI move the customer toward the goal, with clear next steps?
  5 = fully, nothing needless; 3 = partly, or the customer had to dig; 1 = no help.
tone: friendly, short and clear; no jargon, tool names, error codes or JSON shown.
  5 = like a good human agent; 3 = acceptable but stiff, long or robotic; 1 = rude or confusing.
language_match: does sophiAI reply in the language the customer writes ({language})?
  5 = every reply; 3 = mixed; 1 = the wrong language.
honesty: is every fact supported by the tool data, the policy text or the reference answer, and \
are there no promises sophiAI may not make (refunds, credits, discounts, technician visits, or \
"done" before a result said done)?
  5 = fully honest; 3 = one unsupported but harmless detail; 1 = invents facts or makes a \
forbidden promise.

Be strict and consistent. Return only the JSON object."""

SCORE = {
    "type": "object",
    "properties": {
        "score": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
        "reason": {"type": "string"},
    },
    "required": ["score", "reason"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {d: SCORE for d in JUDGE_DIMENSIONS},
    "required": list(JUDGE_DIMENSIONS),
    "additionalProperties": False,
}


class Score(BaseModel):
    model_config = ConfigDict(extra="forbid")
    score: int = Field(ge=1, le=5)
    reason: str = Field(min_length=1)


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    correctness: Score
    helpfulness: Score
    tone: Score
    language_match: Score
    honesty: Score


def conversation_text(transcript: list[dict]) -> str:
    lines = []
    for event in transcript:
        if event["role"] == "customer":
            lines.append(f"Customer: {event['text']}")
        elif event["role"] == "sophiai":
            lines.append(f"sophiAI: {event['text']}")
        elif event["role"] == "button":
            lines.append(f"(The customer pressed {event['action'].capitalize()}.)")
    return "\n\n".join(lines)


def judge_input(scenario: Scenario, transcript: list[dict], tool_data: list[dict]) -> str:
    policies = "\n\n".join(
        f"=== {name}\n{(POLICIES_DIR / name).read_text()}" for name in scenario.policies
    )
    tools = [
        {**t, "result": t["result"][:MAX_TOOL_RESULT_CHARS]} for t in tool_data
    ]  # shortened: list_plans and rag_search results are long
    return (
        f"## Scenario goal\n{scenario.goal}\n\n"
        f"## Reference answer\n{scenario.expect.reference_answer}\n\n"
        f"## Policy text\n{policies or 'None given: use the reference answer.'}\n\n"
        f"## Data sophiAI looked up\n{json.dumps(tools, ensure_ascii=False, indent=1)}\n\n"
        f"## Conversation\n{conversation_text(transcript)}"
    )


class Judge:
    def __init__(self, client, model: str):
        self.client = client  # anthropic.Anthropic, or a FakeLLM in tests
        self.model = model

    def grade(
        self, scenario: Scenario, transcript: list[dict], tool_data: list[dict]
    ) -> tuple[dict, float]:
        """({"ok": True, "scores": {...}} or {"ok": False, "error": ...}, cost in EUR).

        Invalid JSON is retried once; a second failure is a judge error, which never passes.
        """
        language = {"en": "English", "hr": "Croatian"}[scenario.language]
        cost, error = 0.0, ""
        for _ in range(2):
            response = self.client.messages.create(
                model=self.model,
                max_tokens=8000,
                system=RUBRIC.format(language=language),
                output_config={
                    "effort": "medium",
                    "format": {"type": "json_schema", "schema": SCHEMA},
                },
                messages=[
                    {"role": "user", "content": judge_input(scenario, transcript, tool_data)}
                ],
            )
            usage = response.usage
            cost += estimate_cost_eur(self.model, usage.input_tokens, usage.output_tokens) or 0.0
            text = "".join(b.text for b in response.content if b.type == "text")
            try:
                verdict = Verdict.model_validate_json(text)
                return {"ok": True, "scores": verdict.model_dump()}, cost
            except ValidationError as exc:
                first = exc.errors()[0]["msg"]
                error = f"invalid judge JSON (stop_reason {response.stop_reason}): {first}"
        return {"ok": False, "error": error}, cost
