# SophiAI

An AI customer support agent for a fictional telecom, built with FastAPI and the Anthropic API.

## How to run

```bash
# 1. Create and activate the environment
conda env create -f environment.yml
conda activate SophiAI

# 2. Add your API key
cp .env.example .env   # then paste your key into .env

# 3. Run the tests
pytest

# 4. Start the API (then open http://127.0.0.1:8000/health)
uvicorn app.main:app --reload
```
