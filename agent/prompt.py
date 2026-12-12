"""Load the sophiAI system prompt (agent/prompts/) and fill in its {placeholders}."""

from pathlib import Path

from app.config import TODAY
from app.models import Customer

PROMPT_VERSION = "system_v1"  # written into every trace event
PROMPT_FILE = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"
LANGUAGES = {"en": "English", "hr": "Croatian"}


def build_system_prompt(customer: Customer) -> str:
    values = {
        "today": f"{TODAY:%A, %Y-%m-%d}",
        "account_number": customer.account_number,
        "language": LANGUAGES.get(customer.language, "English"),
        "prompt_version": PROMPT_VERSION,
    }
    text = PROMPT_FILE.read_text()
    # replace() instead of format(), so braces elsewhere in the prompt never break it
    for key, value in values.items():
        text = text.replace("{" + key + "}", value)
    return text
