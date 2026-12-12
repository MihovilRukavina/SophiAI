# sophiAI

sophiAI is an AI customer support agent for AdriaTel, a fictional telecom, built with FastAPI and the Anthropic API.

## How to run

```bash
# 1. Create and activate the environment
conda env create -f environment.yml
conda activate SophiAI

# 2. Add your API key
cp .env.example .env   # then paste your key into .env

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

# 8. Start the API (then open http://127.0.0.1:8000/health)
uvicorn app.main:app --reload
```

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
