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
