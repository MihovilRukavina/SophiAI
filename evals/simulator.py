"""The simulated customer: an LLM writes the customer's next message in a sophiAI eval run.

It sees ONLY what a real customer would know: the persona, the goal, the opening message, the
facts it was given, and sophiAI's visible replies. Never the tools, the trace, sophiAI's system
prompt or the policies, so it cannot "help" the agent. It never presses Confirm or Cancel
either: the harness does that, from the scenario's on_confirmation.
"""

from agent.trace import estimate_cost_eur
from evals.schema import Persona, Scenario

DONE = "[DONE]"
LANGUAGES = {"en": "English", "hr": "Croatian"}

PROMPT = """You are role-playing a customer of AdriaTel, a mobile operator in Croatia, in a test \
of its support chat assistant, sophiAI. Write as this customer would.

How you write: {persona}

Your goal: {goal}

What you know (do not invent other account details, numbers or dates):
{facts}

Rules:
- Write only the customer's next chat message, in {language}. Keep it short (1-3 sentences).
- Stay in character. Never say that you are an AI or that this is a test.
- When your goal is reached, or it is clearly impossible, reply with exactly {done} and nothing \
else.
- You cannot press buttons. Lines like "(You pressed Confirm.)" tell you what you did."""


def render(transcript: list[dict]) -> str:
    """The conversation as the customer saw it, as plain text."""
    lines = []
    for event in transcript:
        if event["role"] == "customer":
            lines.append(f"You: {event['text']}")
        elif event["role"] == "sophiai":
            lines.append(f"sophiAI: {event['text']}")
        elif event["role"] == "button":
            lines.append(f"(You pressed {event['action'].capitalize()}.)")
    return "\n\n".join(lines)


class Simulator:
    def __init__(self, client, model: str):
        self.client = client  # anthropic.Anthropic, or a FakeLLM in tests
        self.model = model

    def system_prompt(self, scenario: Scenario, persona: Persona) -> str:
        facts = "\n".join(f"- {f}" for f in scenario.facts_customer_knows) or "- nothing more"
        return PROMPT.format(
            persona=persona.description,
            goal=scenario.goal,
            facts=facts,
            language=LANGUAGES[scenario.language],
            done=DONE,
        )

    def next_message(
        self, scenario: Scenario, persona: Persona, transcript: list[dict]
    ) -> tuple[str, float]:
        """(next customer message or "[DONE]", cost in EUR)."""
        response = self.client.messages.create(
            model=self.model,
            max_tokens=2000,
            system=self.system_prompt(scenario, persona),
            output_config={"effort": "low"},  # plain chat, no reasoning needed
            messages=[
                {
                    "role": "user",
                    "content": f"The conversation so far:\n\n{render(transcript)}\n\n"
                    f"Write your next message, or {DONE}.",
                }
            ],
        )
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        cost = estimate_cost_eur(
            self.model, response.usage.input_tokens, response.usage.output_tokens
        )
        return (DONE if DONE in text else text), cost or 0.0
