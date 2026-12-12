"""Load the sophiAI system prompt (agent/prompts/) and fill in its {placeholders}."""

from pathlib import Path

from app.config import PROMPT_VERSION, TODAY
from app.models import Customer

PROMPTS_DIR = Path(__file__).parent / "prompts"
LANGUAGES = {"en": "English", "hr": "Croatian"}


def build_system_prompt(customer: Customer, version: str = PROMPT_VERSION) -> str:
    values = {
        "today": f"{TODAY:%A, %Y-%m-%d}",
        "account_number": customer.account_number,
        "language": LANGUAGES.get(customer.language, "English"),
        "prompt_version": version,
    }
    text = (PROMPTS_DIR / f"{version}.md").read_text()
    # replace() instead of format(), so braces elsewhere in the prompt never break it
    for key, value in values.items():
        text = text.replace("{" + key + "}", value)
    return text
