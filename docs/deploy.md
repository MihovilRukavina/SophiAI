# Deploying a public sophiAI demo (Fly.io)

Not deployed. These are the steps if you decide to. A public demo spends **your** Anthropic
money, so it always runs with `DEMO_MODE=true` (see "What DEMO_MODE does" below).

## Why Fly.io, and how much memory

The server idles at about 120 MB, but the first policy question loads the embedding model and
torch: a process with the model loaded peaked at about **880 MB** (measured with
`docker stats` and `ru_maxrss` in the container). So it needs **2 GB RAM**; 1 GB is too tight
and the machine would be killed for running out of memory.

- **Fly.io** lets you pick the memory independently of the CPU: a `shared-cpu-1x` machine with
  2 GB costs roughly 11-13 USD a month when it runs all the time (October 2026 prices: check
  https://fly.io/pricing). It builds the Dockerfile on its own builder, and a ~1 GB image is fine.
- **Render** free and Starter instances have 512 MB, which is not enough, and the free one
  sleeps after 15 minutes. Render's first plan with 2 GB costs more than the Fly machine.

**No free tier fits:** any service with enough memory costs money. Plan on paying for the
machine as well as the API.

## Steps

1. Install the CLI and log in (you create the account yourself):

   ```bash
   brew install flyctl        # Windows: pwsh -Command "iwr https://fly.io/install.ps1 -useb | iex"
   fly auth login             # or: fly auth signup
   ```

2. Save this as `fly.toml` in the repository root (change the app name, it must be unique):

   ```toml
   app = "sophiai-demo"
   primary_region = "fra"            # Frankfurt, close to Croatia

   [env]
     DEMO_MODE = "true"
     DEMO_DAILY_BUDGET_EUR = "1.00"

   [http_service]
     internal_port = 8000
     force_https = true
     # Always on: DEMO_MODE reseeds on every start, which also resets today's budget counter,
     # so the machine must not stop and start again when it is idle.
     auto_stop_machines = "off"
     auto_start_machines = true
     min_machines_running = 1

     [[http_service.checks]]
       grace_period = "120s"
       interval = "30s"
       timeout = "5s"
       method = "GET"
       path = "/health"

   [[vm]]
     size = "shared-cpu-1x"
     memory = "2gb"
   ```

3. Create the app and set the secrets. Use a **separate API key** for the demo, so you can
   revoke it without touching your own work:

   ```bash
   fly apps create sophiai-demo
   fly secrets set ANTHROPIC_API_KEY=sk-ant-... CONSOLE_TOKEN="$(openssl rand -hex 16)"
   ```

   Keep the console token in your password manager: you need it to log in at `/console`.
   `fly secrets set` stores secrets encrypted and passes them as environment variables; they
   never go into the image or `fly.toml`.

4. Deploy and open it:

   ```bash
   fly deploy
   fly open                    # the customer chat; the console is at /console
   fly logs                    # "Seeded ..." and "Uvicorn running" on every start
   ```

5. **Set a monthly spending limit in the Anthropic Console** (platform.claude.com, the Limits
   page under Settings). This is the hard cap: everything in sophiAI is an estimate. If your
   account has workspaces, put the demo key in its own workspace with its own spend limit.

To pause it: `fly scale count 0`. To delete it: `fly apps destroy sophiai-demo`.

## Environment variables

| Variable | Where | Value |
|---|---|---|
| `ANTHROPIC_API_KEY` | `fly secrets set` | a separate key for the demo |
| `CONSOLE_TOKEN` | `fly secrets set` | a long random string (`openssl rand -hex 16`) |
| `DEMO_MODE` | `fly.toml` `[env]` | `true` |
| `DEMO_DAILY_BUDGET_EUR` | `fly.toml` `[env]` | `1.00` (default) |

## What DEMO_MODE does (`app/demo.py`)

Before every request that can call the model (a message, Confirm or Cancel):

- **A rate limit:** 20 requests per IP address per 10 minutes, then HTTP 429.
- **A shorter message limit:** 500 characters instead of 2000.
- **A global daily budget:** it sums today's `estimated_cost_eur` in `trace_events`. Once it
  reaches `DEMO_DAILY_BUDGET_EUR`, sophiAI answers "The sophiAI demo has used up its budget for
  today" and the model is not called.
- **Clean data:** the database is reseeded on every start.

Honest limits:

- The numbers are estimates from the token counts and the prices in `app/config.py`, and the
  check runs before a turn, so the last turn of the day can go slightly over the budget.
- The counter lives in the database that is reseeded on start, and the rate limit lives in
  memory, so a restart (a deploy or a crash) resets both. The Anthropic spending limit is what
  really caps the money.
- uvicorn trusts `X-Forwarded-For` only from 127.0.0.1 by default, so behind Fly's proxy it
  most likely sees the proxy's address instead of the visitor's, and visitors share one
  rate-limit bucket. That is stricter, not weaker (check `fly logs` for the client addresses).
  Do not set `FORWARDED_ALLOW_IPS="*"` to fix it: uvicorn then takes the first
  `X-Forwarded-For` entry, which the visitor can write themselves.
- The console token is shared demo authentication, not real logins.
