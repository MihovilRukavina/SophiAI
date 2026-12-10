# sophiAI

sophiAI is an AI customer support agent for AdriaTel, a fictional telecom, built with FastAPI and the Anthropic API.

## How to run

```bash
# 1. Create and activate the environment
conda env create -f environment.yml
conda activate SophiAI

# 2. Add your API key
cp .env.example .env   # then paste your key into .env

# 3. Build the mock database (data/sophiai.db; safe to re-run, always identical)
python -m app.seed

# 4. Run the tests
pytest

# 5. Start the API (then open http://127.0.0.1:8000/health)
uvicorn app.main:app --reload
```
