#!/bin/sh
# sophiAI container start: create the demo data only if it is missing, then start the server.
# A restart keeps the data. RESET_DEMO_DATA=true forces a fresh seed and index;
# DEMO_MODE=true reseeds on every start, so a public demo always starts clean.
set -e

if [ "$RESET_DEMO_DATA" = "true" ] || [ "$DEMO_MODE" = "true" ] || [ ! -f "$SOPHIAI_DB_PATH" ]; then
  python -m app.seed
fi

if [ "$RESET_DEMO_DATA" = "true" ]; then
  python -m rag.build_index
else
  python -m rag.build_index --if-missing
fi

exec uvicorn app.main:app --host 0.0.0.0 --port 8000
