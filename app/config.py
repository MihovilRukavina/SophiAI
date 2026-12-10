"""sophiAI settings in one place."""

import os
from datetime import date
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Fixed "today" for seed data, tools and evals, so every run gives the same answers.
TODAY = date(2026, 12, 10)

# Tests and evals can point sophiAI at a different database file.
DB_PATH = Path(os.getenv("SOPHIAI_DB_PATH", DATA_DIR / "sophiai.db"))
