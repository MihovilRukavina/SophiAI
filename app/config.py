"""sophiAI settings in one place."""

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # lets .env set EMBEDDING_MODEL and the paths below; real env vars win

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Fixed "today" for seed data, tools and evals, so every run gives the same answers.
TODAY = date(2026, 12, 10)

# Tests and evals can point sophiAI at a different database file.
DB_PATH = Path(os.getenv("SOPHIAI_DB_PATH", DATA_DIR / "sophiai.db"))

# RAG over data/policies/. Local multilingual embeddings: customers write in Croatian,
# the policies are in English, and Anthropic has no embeddings API.
EMBEDDING_MODEL = (
    os.getenv("EMBEDDING_MODEL") or "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)
CHROMA_DIR = Path(os.getenv("SOPHIAI_CHROMA_DIR") or DATA_DIR.parent / "chroma_db")
RAG_STRATEGY = "h3_ctx"  # won the retrieval eval against h2; see README "Retrieval"

# rag_search marks its result low_confidence when the best hit scores below this. Picked
# between the average top-1 scores in evals/results/retrieval_h3_ctx.json: in-scope 0.481,
# out-of-scope 0.337, midpoint 0.41 (h2: 0.469 / 0.331). It is a weak signal: 7 of the 20
# real questions (mostly Croatian) score below it, and the out-of-scope Netflix question scores
# 0.569, so the prompt treats it as "escalate unless another tool supports the answer".
RAG_MIN_SCORE = 0.41

# The agent (agent/agent.py). PROMPT_VERSION picks agent/prompts/<version>.md.
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL") or "claude-haiku-5-5"
PROMPT_VERSION = os.getenv("PROMPT_VERSION") or "system_v1"

# The agent evals (evals/run.py): an LLM plays the customer, a stronger LLM grades the replies.
SIMULATOR_MODEL = os.getenv("SIMULATOR_MODEL") or "claude-haiku-5-5"
JUDGE_MODEL = os.getenv("JUDGE_MODEL") or "claude-sonnet-5-5"
ANTHROPIC_TIMEOUT_S = 60.0  # per API call; the client also retries twice (max_retries=2)

# USD per million tokens (input, output), copied in Dec 2026 from the cached Anthropic price
# list. Check them on https://platform.claude.com/docs/en/about-claude/pricing before trusting
# the trace's cost numbers. A model missing here gets no cost estimate.
PRICES_USD_PER_MTOK = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}
EUR_PER_USD = 0.86  # TODO: check today's exchange rate; only used for estimates

# The human console (/console) sends this shared token as the X-Console-Token header.
# Empty means the console API refuses everyone. A demo shortcut, not real authentication.
CONSOLE_TOKEN = os.getenv("CONSOLE_TOKEN", "")

# Public demo protection (app/demo.py, docs/deploy.md): rate limit, shorter messages and a
# global daily budget, so strangers cannot spend the API money. Off unless DEMO_MODE=true.
DEMO_MODE = os.getenv("DEMO_MODE") == "true"
DEMO_DAILY_BUDGET_EUR = float(os.getenv("DEMO_DAILY_BUDGET_EUR") or 1.00)
