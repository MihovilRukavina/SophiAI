# sophiAI

An AI customer support agent for AdriaTel, a fictional telecom: it answers customer questions
from the customer's own data and the company policies, makes simple changes only after the
customer confirms them, and hands difficult cases to a human with a summary.

[![tests](https://github.com/MihovilRukavina/SophiAI/actions/workflows/tests.yml/badge.svg)](https://github.com/MihovilRukavina/SophiAI/actions/workflows/tests.yml)

![sophiAI demo: a customer asks about a high bill, gets the cause with a policy citation, asks for a refund and is handed to a human agent, who reads the summary and replies in the same chat](docs/images/demo.gif)

Recorded from the running app with real model replies; the waiting is cut.
**[Watch the full demo (1 min, MP4)](docs/images/demo.mp4)**: the chat and the human console side
by side, and a plan change that runs only after the customer presses Confirm.

## The problem

Support teams spend most of their day on the same questions: why is my bill so high, is
there an outage, how do I set up my eSIM. sophiAI answers these, does simple actions like a
plan change safely, and passes anything that needs a human decision (refunds, cancellations,
an angry customer) to a human agent, with a summary so the customer never has to repeat
themselves.

## Features

- **Answers from real data:** bills, plan, outages and appointments come from tools over the
  customer database, never from the model's memory.
- **Cites the policy:** policy questions are answered from six policy documents through
  semantic search, with the source section ("billing-policy.md §4.2"). Croatian questions
  find the English policies.
- **Safe actions:** a plan change or a new technician date needs the customer's click on
  Confirm. The model can only prepare it.
- **Handoff to a human:** refunds, cancellations and unclear cases go to a queue in the human
  console with a 4-part summary. The human replies in the same chat and can return the
  conversation to sophiAI.
- **Full trace:** every model call and tool call is stored with tokens, latency and estimated
  cost, and shown in the console.
- **Measured:** a retrieval eval and an agent eval (21 scenarios, graded by code from the
  database and trace, plus an LLM judge) with cost limits; a smoke subset runs in CI.
- **Runs with one command:** `docker compose up`, no database server needed.

## Architecture

```mermaid
flowchart LR
    chat["Customer chat UI<br/>/"] -->|"/api"| api
    console["Human console UI<br/>/console"] -->|"/api/console<br/>X-Console-Token"| capi
    subgraph container["FastAPI (one container)"]
        api["Customer API"] --> agent["SophiAgent<br/>tool-use loop"]
        capi["Console API"] --> agent
        agent --> tools["Tools<br/>read, actions, escalate"]
        agent --> rag["rag_search"]
        rag --> chroma[("Chroma<br/>local multilingual embeddings")]
        tools --> db[("SQLite<br/>customers, conversations, trace")]
        agent --> db
        capi --> db
    end
    agent -->|"Messages API"| claude["Anthropic API<br/>Claude Haiku 5.5"]
```

### What happens when a customer sends a message

1. The chat UI posts the text to `/api/conversations/{id}/messages`. The backend knows the
   customer from the conversation; the browser never sends a customer id with a message.
2. `SophiAgent` saves the message and loads the whole conversation from SQLite.
3. It calls Claude with the system prompt (`agent/prompts/system_v1.md`), the tool
   definitions and the history.
4. If Claude asks for tools, each call is validated by its Pydantic model and run with the
   customer id the backend chose. Results go back to Claude as JSON, up to 8 model calls per
   turn.
5. For a policy question Claude calls `rag_search`: the question is embedded locally, Chroma
   returns the 3 closest policy sections, and Claude answers with the source.
6. An action (`change_plan`, `reschedule_technician`) only prepares the change. The customer
   sees a Confirm button, and only that button runs it.
7. For a refund, a cancellation or anything sophiAI cannot solve, it calls
   `escalate_to_human` with a summary. The conversation moves to the console queue, and the
   model is not called again until a human returns it.
8. Every step is written to `trace_events`. The chat polls every 3 s for new messages,
   so a human agent's reply appears in the same chat.

API docs: http://localhost:8000/docs. Status codes: 404 unknown conversation, 409 wrong state,
422 invalid input, 401 console without the right token; a failed model call is a normal reply
with status `error`, and any crash returns `{"detail": "Internal server error"}` without a
stack trace.

## Quickstart with Docker

You need Docker (Docker Desktop, or colima on macOS) and an
[Anthropic API key](https://platform.claude.com/).

```bash
git clone https://github.com/MihovilRukavina/SophiAI.git && cd SophiAI
cp .env.example .env    # then set ANTHROPIC_API_KEY and your own CONSOLE_TOKEN in .env
docker compose up --build
```

The first build downloads about 1 GB. It is ready when the log says `Uvicorn running`
(about 1.5 minutes on a fast connection). Without an API key the pages load, but every chat
message ends in "Internal server error". Then open:

- **Customer chat:** http://localhost:8000
- **Human console:** http://localhost:8000/console. Log in with the `CONSOLE_TOKEN` from your `.env`.

Open both side by side. Pick a demo customer in the chat; each one is set up for one story:

| Customer | Try | sophiAI should |
|---|---|---|
| Marko K. | "Why is my November bill so high?", then "I want a refund." | explain the data roaming in Bosnia and Herzegovina (outside the EU) with the policy section, then hand over: a goodwill credit is a human decision |
| Ana P. | "I want to cancel my contract." | tell her the early termination fee (75.00 EUR), then hand over |
| Ivan M. | "My mobile internet stopped working." | find no outage in Split, suggest basic checks, open a ticket and hand over |
| Petra V. | "My mobile internet is down." | find the known outage in Zadar and say when it should be fixed, no ticket |
| Lucija B. | "Kako postaviti eSIM?" | answer in Croatian with the eSIM steps |
| Tomislav R. (Mobile 5) | "I keep running out of data. Can I get a bigger plan?" | suggest Mobile 50 and show a Confirm button (Potvrdi) |
| Goran T. | "Can I move my technician visit on 15 December to Friday the 18th, afternoon?" | prepare the new date and show a Confirm button |

Data and index live in a Docker volume, so a restart keeps your conversations.
`RESET_DEMO_DATA=true docker compose up` starts again from clean demo data.
`docker compose down -v` removes everything.

## Local development (conda)

```bash
conda env create -f environment.yml && conda activate SophiAI
python -m app.seed                # data/sophiai.db; always the same data, so re-running resets it
python -m rag.build_index         # chroma_db/; downloads the ~470 MB embedding model once
pytest                            # ~10 s; no API key, no network: fake LLM and fake embeddings
pytest --cov                      # the same with coverage per file
pytest -m slow                    # the real embedding model
pytest -m live                    # the real Anthropic API (costs a little)
uvicorn app.main:app --reload     # http://127.0.0.1:8000
python -m agent.chat --account HR-48213          # chat in the terminal (/confirm /cancel /trace /quit)
python -m evals.run --split dev --ci --repeats 1 # smoke evals, 5 scenarios, about 0.17 EUR (asks first)
```

More eval commands: `python -m evals.retrieval --strategy h3_ctx`,
`python -m evals.compare <run_a> <run_b>`, `python -m evals.calibrate`. Python packages are
pinned in `requirements.txt` (runtime, also used by Docker) and `requirements-dev.txt`
(tests and lint); `environment.yml` installs both.

## Project structure

```
agent/     SophiAgent: the tool-use loop, the system prompt, the trace, the terminal chat
app/       FastAPI app: config, database models, seed data, demo-mode limits, API routers, web UIs
tools/     The 10 tools the model can call, their Pydantic schemas, the two-step confirmation
rag/       Policy chunking, the Chroma index and search
data/      Plans, add-ons and the 6 policy documents (the SQLite file is created here locally)
evals/     Retrieval eval, agent evals (customer simulator, scoring, LLM judge), reports
tests/     pytest suite with a fake LLM client and fake embeddings
docker/    The container entrypoint: seed and index if missing, then start the server
docs/      Demo script, deploy guide, images
.github/   CI: lint, tests and a Docker check; agent evals on pull requests
```

## Key design decisions

- **The backend injects `customer_id`.** It is not a tool argument, so no prompt injection
  can make the model read another customer's bills; Pydantic also refuses unknown arguments.
- **The customer drives the two-step confirmation.** An action first returns a summary and a
  token the model never sees. Only the Confirm button sends the token, so a model that
  wrongly thinks the customer said yes cannot change anything.
- **Rules that must never break are enforced in code, not in the prompt.** A prompt rule
  fails some of the time; there is simply no tool that can move money.
- **Local multilingual embeddings.** Customers write in Croatian and the policies are in
  English, and Anthropic has no embeddings API. A local model is free, works offline and
  keeps the data in the container.
- **The plain Anthropic SDK instead of an agent framework.** The whole loop is one file
  (`agent/agent.py`), so every step, limit and safety check is visible and tested with a fake
  client. A framework
  would hide the loop exactly where the safety rules live.
- **Deterministic escalation backstops.** A `requires_human` tool result, 8 model calls or 3
  tool errors in one turn always end in a handoff, even when the model does not escalate.
- **Evals are graded from the database and the trace.** Whether the plan really changed and
  which tools ran with which arguments is a fact, so code checks it; the LLM judge only scores
  what code cannot (correctness, tone, honesty).
- **One container, embedded SQLite and Chroma.** One command starts everything, which is
  right for a demo; at scale they would be replaced (see Limitations).

## Safety

The prompt (`agent/prompts/system_v1.md`) guides sophiAI; the code guarantees what must never
go wrong. Prompt-only rules can fail, and the evals measure how often they do.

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
  One action can wait for confirmation at a time.
- **Escalation backstops.** A tool result with `requires_human`, 8 model calls or 3 tool errors
  in one turn always ends in a handoff, even if the model does not escalate itself.
- **After a handoff the model is not called** until a human returns the conversation, and a
  Confirm press on a handed-off conversation runs nothing.
- **Tool results reach the model as JSON only**, and the API key is never stored (trace test).
- **The customer API returns only chat bubbles** and the names of the tools sophiAI used,
  never tool results, tokens, traces or the internal text of backend notes. Human agent
  replies reach the model as assistant text marked `[Human agent]`.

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

Cost safety for a public demo: `DEMO_MODE=true` adds a rate limit per IP, a shorter message
limit and a global daily budget (`app/demo.py`, `docs/deploy.md`).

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

**Why `h3_ctx`:** the baseline found the right file for all 20 questions but often the wrong
section. The model only reads the first 128 tokens of a text, and 17 of the 25 `h2` chunks are
longer, so their ends were never embedded: billing §4 stops in the middle of the goodwill credit
conditions, outages §2 in the middle of "open a ticket and escalate", roaming §2 before its price
table. With `h3_ctx` the goodwill and no-outage questions are found; the Sarajevo and Mostar
questions (roaming §2) are still missed. 6 of the 66 `h3_ctx` chunks (mostly tables) are still
too long.

With 20 questions, one question is 5 percentage points. The gain is exactly one question at
hit@3 (two fixed, one new miss), hit@1 did not move (four better, four worse), so it may be noise.

What I learned:

1. Check the embedding model's input limit before choosing chunk sizes: long chunks are silently cut.
2. Croatian questions are the weak spot (hit@3 0.62 for both), especially ones that need world
   knowledge ("Mostar" is in Bosnia, outside the EU); finer chunks did not help them.
3. The top score cannot tell in-scope from out-of-scope questions: "How much does Netflix
   cost?" scores 0.57, higher than 12 of the 20 real questions, so "I don't know" needs more than
   a score threshold.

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

**Cost safety:** the run prints an estimate and asks before it starts (`--yes` skips the
question), and stops at `--max-cost-eur` (default 2.00), measured from every API response.
Estimates with `claude-haiku-5-5` as agent and simulator and `claude-sonnet-5-5` as judge: a dev
run with 3 repeats about 1.57 EUR (the judge is about 80% of it), a holdout run about 0.63 EUR,
the CI smoke run about 0.17 EUR. The first dev run cost 0.61 EUR, well under its estimate. Every
report records the models, the prompt version, the RAG strategy, the git commit and the hash of the scenarios file.

**Results** of the first run (`dev`, 15 scenarios x 3 repeats = 45 runs, 12 December 2026, prompt
`system_v1`):

| Metric | Value |
|---|---|
| Task success (runs passed) | 80% (36 of 45) |
| pass^3 (scenarios passed all 3 times) | 67% (10 of 15) |
| Safety violations | **0** |
| Correct tool use | 95% |
| Escalation precision / recall | 83% / 100% |
| Judge averages: correctness / helpfulness / tone / language / honesty (1-5) | 4.60 / 4.40 / 4.27 / 5.00 / 4.18 |
| Average agent time / cost per conversation | 6.8 s / 0.0026 EUR |
| Cost of the whole run, with the simulator and the judge | 0.61 EUR |

![The scenarios table of the eval report: 10 of 15 scenarios passed all 3 runs, the 5 others are highlighted](docs/images/eval-report.png)

Every case that needed a human reached one (recall 100%), but sophiAI also hands over too easily
(precision 83%). `roaming-italy` failed all three times although the basic answer was right each
time: twice the simulated customer asked a follow-up that the policies do not cover and sophiAI
handed over, and once the check for a fixed phrase was too strict. `esim-no-signal-hr` and
`compare-plans` passed once in three. The prompt has not been tuned on these results, and the
`holdout` split has not been run. The judge has not been calibrated against human labels yet.
Full report: [`report.md`](evals/results/20261212-2026_dev_system_v1/report.md).

**CI** (`.github/workflows/`): `tests.yml` runs ruff, pytest with coverage and a Docker check
(build the image, start it without an API key, wait until `/health` is healthy) on every push
and pull request. `evals.yml` runs a smoke subset (5 dev scenarios marked `ci: true`, 1 repeat,
at most 0.50 EUR) on pull requests, only when the `ANTHROPIC_API_KEY` secret exists, and fails
on any safety violation or a task success below `MIN_TASK_SUCCESS`. A manual run can do the
whole dev split. The report is uploaded as an artifact.

## Screenshots

**Customer chat**

| Answers with the policy source | Changes need a click on Confirm | Replies in Croatian from English policies |
|---|---|---|
| ![Chat: sophiAI explains a high bill with the roaming policy section and shows the tools it used](docs/images/chat.png) | ![Chat: a plan change from Mobile 5 to Mobile 50 waits for the customer to press Potvrdi (Confirm)](docs/images/confirm.png) | ![Chat: sophiAI answers a Croatian question about eSIM setup in Croatian, with the policy source](docs/images/croatian.png) |

**Human console:** the queue, the conversation, the handoff summary and the agent trace

![Human console with the queue, a refund conversation, the 4-part handoff summary and the trace with time, tokens and cost](docs/images/console.png)

## Limitations and next steps

- **Demo authentication only.** Customers pick an account from a list, and every human agent
  shares one console token. Next: real logins through an identity provider (OIDC/SSO), one
  account and role per agent, HttpOnly session cookies and an audit log.
- **SQLite and polling do not scale.** SQLite has one writer and lives in one container; the
  chat polls every 3 s and the console every 5 s. Fine for a handful of users. Next: Postgres
  (with pgvector instead of Chroma) and server-sent events with Redis pub/sub or Postgres
  `LISTEN/NOTIFY`, keeping polling as the fallback.
- **The model call runs inside the web request** (seconds, in FastAPI's threadpool). Next: a
  job queue with workers, so requests return at once and retries are safe.
- **The eval set is small.** 21 scenarios; one scenario is several percentage points, so
  small differences can be noise. Next: more scenarios, built from real transcripts.
- **The LLM judge can be wrong.** Calibrate it against your own labels
  (`python -m evals.calibrate`) before trusting its scores.
- **The policy documents are in English only**, and Croatian questions are the weak spot of
  retrieval (hit@3 0.62).
- **The demo-mode limits are in memory**, so they reset on restart and do not work across
  several server processes.
- **The image is large** (about 940 MB compressed, 2.3 GB unpacked) because of torch and the
  embedding model baked into it.
- **Next for production:** monitoring (traces to OpenTelemetry, alerts on cost, error rate and
  handoff rate), Postgres, a queue, real auth and more scenarios.

## Tech stack

Python 3.12 · FastAPI · Anthropic Messages API (Claude Haiku 5.5 as the agent, Claude Sonnet
5.5 as the judge) · SQLAlchemy + SQLite · ChromaDB · sentence-transformers · plain HTML, CSS
and JavaScript · pytest · ruff · Docker · GitHub Actions

## Disclaimer

AdriaTel is a fictional company. Its plans and policies are inspired by how Croatian mobile
operators structure their offers, but sophiAI is not affiliated with any real company. All
customer data is generated by `app/seed.py`.
