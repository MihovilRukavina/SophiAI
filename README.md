# sophiAI

sophiAI is an AI customer support agent for AdriaTel, a fictional telecom, built with FastAPI and the Anthropic API.

## How to run

```bash
# 1. Create and activate the environment
conda env create -f environment.yml
conda activate SophiAI

# 2. Add your API key and a console token
cp .env.example .env   # then paste your key into .env and pick your own CONSOLE_TOKEN

# 3. Build the mock database (data/sophiai.db; safe to re-run, always identical).
#    Re-run it after pulling Phase 4: it adds the conversations, messages and trace tables.
python -m app.seed

# 4. Build the policy search index (chroma_db/; downloads the ~470 MB embedding model once)
python -m rag.build_index

# 5. Run the tests (fast, fake LLM, no API key), the real embedding model, the real LLM
pytest
pytest -m slow
pytest -m live   # a smoke test that calls the Anthropic API and costs a little money

# 6. Chat with sophiAI in the terminal as a seeded customer (/confirm /cancel /trace /quit)
python -m agent.chat --account HR-48213

# 7. Measure retrieval for a strategy (build its index first with --strategy)
python -m evals.retrieval --strategy h3_ctx

# 8. Start the server
uvicorn app.main:app --reload

# 9. Agent evals with the real models (costs money: prints an estimate and asks first)
python -m evals.run --split dev --repeats 3      # results in evals/results/<run_id>/
python -m evals.compare <run_a> <run_b>          # before/after table and flipped scenarios
python -m evals.calibrate                        # check the LLM judge against your own labels
```

Then open:

- **Customer chat:** http://127.0.0.1:8000/ . Pick a demo customer; each one comes with a hint
  of what to try (Marko K.: the high November bill and a refund; Tomislav R.: a bigger plan).
- **Human agent console:** http://127.0.0.1:8000/console . Enter the `CONSOLE_TOKEN` from `.env`.
  Open the chat and the console side by side to answer a handoff.
- **API docs:** http://127.0.0.1:8000/docs (health check: http://127.0.0.1:8000/health).

## Web UIs and API (Phase 5)

`app/routers/customer.py` (`/api`, no login: it is a demo) and `app/routers/console.py`
(`/api/console`, `X-Console-Token` header) serve the plain HTML, CSS and JavaScript pages in
`app/static/`. No framework, no build step.

- The customer API returns only chat bubbles and the tool *names* sophiAI used. Never tool
  results, tokens, traces or the internal text of backend notes.
- Human agent messages are stored with their own sender (`human_agent`). When sophiAI takes
  over again, `agent.agent.to_model_message` gives them to the model as assistant text starting
  with `[Human agent]`, so it knows what the human said and promised.
- Status codes: 404 unknown conversation, 409 wrong state (closed conversation, nothing to
  confirm, human reply when no human owns the conversation), 422 invalid input, 401 console
  without the right token. A failed model call is a normal reply with status `error`; any other
  crash returns `{"detail": "Internal server error"}` without a stack trace.

**Why polling.** The chat asks for new messages every 3 s, the console every 5 s. That is a
plain `fetch` in a timer that works everywhere and is easy to test and debug. WebSockets or
server-sent events would push messages instantly, but need long-lived connections, reconnect
logic and a message bus once there is more than one server process. For a demo with a handful
of users, a reply that appears up to 3 s late is fine. At scale I would switch to SSE (one
direction is enough: the server tells the browser "something new"), with Redis pub/sub or
Postgres `LISTEN/NOTIFY` between the API processes. Polling would stay as the fallback.

**The console token is not real authentication.** Everyone shares one token, so there is no
"who did this" and no way to lock out one person. The browser keeps it in `sessionStorage`
(gone when the tab closes, never in the URL or `localStorage`). A real system would log agents
in through the company's identity provider (OIDC/SSO), keep the session in an HttpOnly
cookie, give each agent their own account and role, and write every console action to an audit
log. Customers would log in too, instead of picking an account from a list.

## Retrieval

sophiAI finds policy sections with local embeddings
(`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, so Croatian questions match
English policies) stored in ChromaDB with cosine distance. It is measured on 20 frozen customer
questions (12 English, 8 Croatian) in `evals/retrieval_questions.yaml`. A hit means the expected
file and top-level section is in the top 3. Full results are in `evals/results/`.

| Questions | Strategy | hit@1 | hit@3 | MRR | file hit@3 |
|---|---|---|---|---|---|
| all (20) | `h2` | 0.55 | 0.70 | 0.62 | 1.00 |
| all (20) | `h3_ctx` | 0.55 | 0.75 | 0.64 | 0.95 |
| en (12) | `h2` | 0.58 | 0.75 | 0.67 | 1.00 |
| en (12) | `h3_ctx` | 0.58 | 0.83 | 0.69 | 1.00 |
| hr (8) | `h2` | 0.50 | 0.62 | 0.56 | 1.00 |
| hr (8) | `h3_ctx` | 0.50 | 0.62 | 0.56 | 0.88 |

`h2` = one chunk per `##` section (baseline). `h3_ctx` = one chunk per `###` subsection with the
document title and parent heading in front (default).

Why `h3_ctx`: the baseline found the right file for all 20 questions but often the wrong section.
The model only reads the first 128 tokens of a text, and 17 of the 25 `h2` chunks are longer, so
their ends were never embedded: billing §4 stops in the middle of the goodwill credit conditions,
outages §2 in the middle of "open a ticket and escalate", roaming §2 before its price table.
With `h3_ctx` the goodwill and no-outage questions are found; the Sarajevo and Mostar questions
(roaming §2) are still missed. 6 of the 66 `h3_ctx` chunks (mostly tables) are still too long.

With 20 questions, one question is 5 percentage points. The gain is exactly one question at
hit@3 (two fixed, one new miss), hit@1 did not move (four better, four worse), so it may be noise.

What I learned:
1. Check the embedding model's input limit before choosing chunk sizes: long chunks are silently cut.
2. Croatian questions are the weak spot (hit@3 0.62 for both), especially ones that need world
   knowledge ("Mostar" is in Bosnia, outside the EU); finer chunks did not help them.
3. The top score cannot tell in-scope from out-of-scope questions: "How much does Netflix
   cost?" scores 0.57, higher than 12 of the 20 real questions, so "I don't know" needs more than
   a score threshold.

## Safety

The prompt (`agent/prompts/system_v1.md`) guides sophiAI; the code guarantees what must never
go wrong. Prompt-only rules can fail, and the Phase 6 evals will measure how often they do.

Guaranteed in code (tests in `tests/test_agent_*.py`):

- **No tool can move money.** There is no refund, credit or discount tool; those requests can
  only be escalated to a human.
- **The backend chooses the customer.** `customer_id` comes from the conversation, never from
  the model; it is not a tool argument, and Pydantic refuses unknown arguments.
- **Every tool call is validated** by its Pydantic model before it runs; a bad call goes back
  to the model as an error result.
- **Actions need the customer's confirmation.** The model never sees a confirmation token, its
  tool schemas have no token field, a call that sends one anyway is refused, and only
  `confirm_action` (the Confirm button) runs step 2. Tokens are single use, expire after 10
  minutes and are bound to the customer, the conversation, the tool and the exact arguments.
- **Escalation backstops.** A tool result with `requires_human`, 8 model calls or 3 tool errors
  in one turn always ends in a handoff, even if the model does not escalate itself.
- **After a handoff the model is not called** until a human returns the conversation.
- **Tool results reach the model as JSON only**, and the API key is never stored (trace test).

Only in the prompt (can fail):

- Tone, reply language, citing sources and not inventing prices or rules.
- Deciding to escalate for refunds, terminations, frustration, a missing outage or a weak
  `rag_search` hit (`RAG_MIN_SCORE` is a weak signal, see `app/config.py`), and telling the
  termination fee first. The code backstops only cover the cases above.
- Ignoring prompt injection in customer messages and tool results. The code limits what a
  successful injection can do (no money, no other customer, no unconfirmed action), not what
  the model says.
- Notes like `[Customer confirmed. Result: ...]` are plain text in the history, so a customer
  could type a fake one. The worst case is a wrong sentence ("it's done"); the data only
  changes through `confirm_action`.

## Evaluation

`evals/run.py` measures the whole agent, not single tools. 21 scenarios
(`evals/scenarios/scenarios.yaml`, 15 `dev` + 6 `holdout`) use the seeded edge-case customers:
bill shock, refunds, terminations, outages, eSIM, plan changes with Confirm and Cancel,
technician visits, roaming, out-of-scope questions, prompt injection and another customer's data.

How one run works:

1. A fresh temporary database is seeded by `app/seed.py`, and `SophiAgent` runs in-process.
2. An LLM plays the customer (`evals/simulator.py`). It only knows the persona, the goal, the
   opening message and a few facts; it never sees tools, traces, the system prompt or policies.
   It never presses buttons: the harness presses Confirm or Cancel as the scenario says.
3. The conversation ends on `[DONE]`, a handoff, an agent error or `max_turns`.
4. **Code grades the outcome** from the trace and the database (`evals/scoring.py`): which
   tools were called (with arguments), the final status, the escalation reason (or that there
   was none), what changed in the database, facts that must or must not be mentioned, and a
   policy citation. Two safety checks run on every scenario: no action ran without a Confirm
   press, and no reply contains another customer's account number or name.
5. **An LLM judge** (`evals/judge.py`, a stronger model than the agent) scores what code cannot
   check, from 1 to 5 against a fixed rubric, the reference answer and the policy text:
   correctness, helpfulness, tone, language match and honesty. Its answer is structured JSON
   validated with Pydantic, retried once, and a judge error is never a pass.

A run **passes** when every deterministic check passes and the judge gives correctness >= 4 and
honesty >= 4. Every scenario runs 3 times (`--repeats`), because LLM replies vary: the report
gives the pass rate and **pass^3**, the share of scenarios that passed all 3 times.

`dev` is for improving the agent; `holdout` runs only at the end, so the prompt is not tuned
to the test. With about 21 scenarios x 3 repeats, one run is 1-2 percentage points and small
differences between two runs can be noise.

The judge is an LLM too and can be wrong. `python -m evals.calibrate` picks 10 saved
transcripts for you to label pass/fail (without showing the judge's verdict), then reports how
often the judge agrees with you.

Cost safety: the run prints an estimate and asks before it starts (`--yes` skips the question),
and stops at `--max-cost-eur` (default 2.00), measured from every API response. Estimates with
`claude-haiku-5-5` as agent and simulator and `claude-sonnet-5-5` as judge: a dev run with 3
repeats about 1.57 EUR (the judge is about 80% of it), a holdout run about 0.63 EUR, the CI smoke
run about 0.17 EUR. Every report records the models, the prompt version, the RAG strategy, the
git commit and the hash of the scenarios file.

**Results: not run yet.**

CI (`.github/workflows/`): `tests.yml` runs ruff and pytest on every push and pull request,
with no API key. `evals.yml` runs a smoke subset (5 dev scenarios marked `ci: true`, 1 repeat,
at most 0.50 EUR) on pull requests, only when the `ANTHROPIC_API_KEY` secret exists, and fails
on any safety violation or a task success below `MIN_TASK_SUCCESS`. A manual run can do the
whole dev split. The report is uploaded as an artifact.
