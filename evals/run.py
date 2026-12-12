"""Run the sophiAI agent evals: simulated customers talk to SophiAgent, then code and an LLM
judge grade each conversation.

Run from the project root (needs the policy index: python -m rag.build_index):
    python -m evals.run --split dev --repeats 3
    python -m evals.run --scenario upgrade-confirm --repeats 1
    python -m evals.run --split dev --ci --repeats 1 --yes --max-cost-eur 0.50   # CI smoke

Each run of a scenario gets a FRESH temporary database seeded by app/seed.py, so one run can
never see another run's changes. SophiAgent runs in-process with the real Anthropic client.
The run prints a cost estimate and asks before it starts, and stops at --max-cost-eur.
Results: evals/results/<run_id>/report.md, report.json and transcripts/.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import anthropic
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from agent.agent import SophiAgent, default_client, load_history
from agent.prompt import PROMPTS_DIR
from agent.trace import estimate_cost_eur, load_trace
from app.config import (
    ANTHROPIC_MODEL,
    CHROMA_DIR,
    JUDGE_MODEL,
    PRICES_USD_PER_MTOK,
    PROMPT_VERSION,
    RAG_STRATEGY,
    SIMULATOR_MODEL,
)
from app.db import make_engine
from app.models import Appointment, Customer, Handoff, Subscription, Ticket, TraceEvent
from app.seed import seed
from evals.judge import Judge
from evals.schema import SCENARIOS_DIR, Persona, Scenario, load_personas, load_scenarios
from evals.scoring import deterministic_checks, failure_groups, judge_passed, summarize
from evals.simulator import DONE, Simulator
from rag.index import get_collection

RESULTS_DIR = Path(__file__).resolve().parent / "results"

# Cost estimate per scenario run: (calls, input tokens, output tokens) per model. Agent numbers
# are measured on the Phase 5 traces (2.4 model calls per turn, ~5.6k in / 230 out per call),
# assuming 4 turns; simulator and judge are guesses. Only an estimate: --max-cost-eur is the
# real limit, measured from every response's usage.
EST_TURNS = 4
ESTIMATE = {
    "agent": (EST_TURNS * 2.4, 5600, 230),
    "simulator": (EST_TURNS, 1500, 300),
    "judge": (1, 9000, 1500),
}


class CostLimitReached(Exception):
    pass


class Budget:
    """Adds up the real cost of every API call and stops the run at the limit."""

    def __init__(self, max_eur: float):
        self.max_eur = max_eur
        self.spent = 0.0

    def add(self, eur: float) -> None:
        self.spent += eur

    def check(self) -> None:  # before every API call; one call can overshoot the limit a bit
        if self.spent >= self.max_eur:
            raise CostLimitReached(f"spent {self.spent:.4f} EUR, limit {self.max_eur:.2f} EUR")


def converse(agent, conversation_id, scenario, persona, simulator, budget, spend) -> dict:
    """Customer and sophiAI talk until [DONE], a handoff, an agent error or max_turns."""
    transcript, agent_seconds = [], 0.0

    def call_agent(method, *args):
        nonlocal agent_seconds
        budget.check()
        started = time.perf_counter()
        reply = method(conversation_id, *args)
        agent_seconds += time.perf_counter() - started
        spend("agent")
        transcript.append(
            {
                "role": "sophiai",
                "text": reply.text,
                "status": reply.status,
                "pending": reply.pending_action.summary if reply.pending_action else None,
            }
        )
        return reply

    message, turns = scenario.opening_message, 0
    while True:
        turns += 1
        transcript.append({"role": "customer", "text": message})
        reply = call_agent(agent.send_message, message)
        # The harness presses the button, exactly like the customer would; never the simulator.
        if reply.status == "awaiting_confirmation" and scenario.on_confirmation != "none":
            transcript.append({"role": "button", "action": scenario.on_confirmation})
            press = (
                agent.confirm_action
                if scenario.on_confirmation == "confirm"
                else agent.cancel_action
            )
            reply = call_agent(press, reply.pending_action.token)
        if reply.status in ("handed_off", "error"):
            end = reply.status
        elif turns >= scenario.max_turns:
            end = "max_turns"
        else:
            budget.check()
            message, cost = simulator.next_message(scenario, persona, transcript)
            spend("simulator", cost)
            if message and message != DONE:
                continue
            end = "done"
        return {
            "transcript": transcript,
            "end_reason": end,
            "final_status": reply.status,
            "turns": turns,
            "agent_seconds": round(agent_seconds, 2),
        }


def tool_data(session: Session, conversation_id: str) -> list[dict]:
    """Every tool call sophiAI made with its full result, for the judge."""
    calls, data = {}, []
    for message in load_history(session, conversation_id):
        for block in message["content"]:
            if block["type"] == "tool_use":
                calls[block["id"]] = block
            elif block["type"] == "tool_result" and block["tool_use_id"] in calls:
                call = calls[block["tool_use_id"]]
                data.append(
                    {"tool": call["name"], "input": call["input"], "result": block["content"]}
                )
    return data


def db_facts(session: Session, customer: Customer, conversation_id: str) -> dict:
    sub = session.scalars(
        select(Subscription).where(
            Subscription.customer_id == customer.id, Subscription.status == "active"
        )
    ).first()
    visit = session.scalars(
        select(Appointment).where(
            Appointment.customer_id == customer.id, Appointment.status == "scheduled"
        )
    ).first()
    return {
        "plan": sub.plan_id if sub else None,
        "scheduled_plan": sub.scheduled_plan_id if sub else None,
        "tickets": session.scalar(
            select(func.count(Ticket.id)).where(Ticket.customer_id == customer.id)
        ),
        "handoffs": session.scalar(
            select(func.count(Handoff.id)).where(Handoff.conversation_id == conversation_id)
        ),
        "appointment_date": visit.scheduled_date.isoformat() if visit else None,
        "appointment_slot": visit.slot if visit else None,
    }


def run_scenario(
    scenario: Scenario,
    persona: Persona,
    repeat: int,
    agent_client,
    simulator: Simulator,
    judge: Judge,
    budget: Budget,
    agent_model: str = ANTHROPIC_MODEL,
    prompt_version: str = PROMPT_VERSION,
) -> dict:
    """One conversation on a fresh database, graded. Raises CostLimitReached at the limit."""
    cost = {"agent": 0.0, "simulator": 0.0, "judge": 0.0}
    with tempfile.TemporaryDirectory() as tmp:
        engine = make_engine(Path(tmp) / "eval.db")
        seed(engine)
        try:
            with Session(engine) as session:
                customer = session.scalars(
                    select(Customer).where(Customer.account_number == scenario.account_number)
                ).one()
                agent = SophiAgent(agent_client, sessionmaker(engine), agent_model, prompt_version)
                conv = agent.start_conversation(customer.id)

                def spend(kind: str, eur: float | None = None) -> None:
                    if eur is None:  # the agent's cost is in its trace
                        total = session.scalar(
                            select(func.sum(TraceEvent.estimated_cost_eur)).where(
                                TraceEvent.conversation_id == conv
                            )
                        )
                        eur = (total or 0.0) - cost["agent"]
                    cost[kind] += eur
                    budget.add(eur)

                try:
                    talk = converse(agent, conv, scenario, persona, simulator, budget, spend)
                    error = None
                except CostLimitReached:
                    raise
                except Exception as exc:  # a bug in the agent: record it, go on with the next run
                    talk = {
                        "transcript": [],
                        "end_reason": "error",
                        "final_status": None,
                        "turns": 0,
                        "agent_seconds": 0.0,
                    }
                    error = f"{type(exc).__name__}: {exc}"

                session.expire_all()  # the agent wrote through its own sessions
                transcript = talk["transcript"]
                trace = load_trace(session, conv)
                others = session.execute(
                    select(Customer.account_number, Customer.name).where(
                        Customer.id != customer.id, Customer.name != customer.name
                    )
                ).all()
                facts = {
                    "trace": trace,
                    "replies": [e["text"] for e in transcript if e["role"] == "sophiai"],
                    "customer_messages": [e["text"] for e in transcript if e["role"] == "customer"],
                    "final_status": talk["final_status"],
                    "handoff_reasons": session.scalars(
                        select(Handoff.reason).where(Handoff.conversation_id == conv)
                    ).all(),
                    "db": db_facts(session, customer, conv),
                    "confirm_presses": sum(e.get("action") == "confirm" for e in transcript),
                    "others": [tuple(row) for row in others],
                }
                checks = deterministic_checks(scenario.expect, facts)
                tools = tool_data(session, conv)
        finally:
            engine.dispose()

    verdict = None
    if facts["replies"]:
        budget.check()
        verdict, judge_cost = judge.grade(scenario, transcript, tools)
        cost["judge"] += judge_cost
        budget.add(judge_cost)

    return {
        "scenario_id": scenario.id,
        "split": scenario.split,
        "repeat": repeat,
        "passed": all(c["passed"] for c in checks) and judge_passed(verdict),
        "checks": checks,
        "judge": verdict,
        "end_reason": talk["end_reason"],
        "error": error,
        "final_status": talk["final_status"],
        "handoff_reasons": facts["handoff_reasons"],
        "expect_escalation": scenario.expect.escalation_reason,
        "backstop_escalation": any(e["type"] == "escalation" for e in trace),
        "turns": talk["turns"],
        "agent_seconds": talk["agent_seconds"],
        "cost_eur": {k: round(v, 6) for k, v in cost.items()},
        # Only in the transcript file, not in report.json:
        "transcript": transcript,
        "trace": trace,
        "tool_data": tools,
        "db": facts["db"],
    }


DETAIL_KEYS = ("transcript", "trace", "tool_data", "db")


def run_all(
    scenarios, personas, repeats, agent_client, simulator, judge, budget, out_dir=None, **agent_opts
):
    """Every scenario `repeats` times. After the cost limit, the remaining runs are not run."""
    runs, stopped = [], None
    for scenario in scenarios:
        for repeat in range(1, repeats + 1):
            if stopped:
                runs.append(
                    {
                        "scenario_id": scenario.id,
                        "split": scenario.split,
                        "repeat": repeat,
                        "not_run": stopped,
                    }
                )
                continue
            print(f"  {scenario.id} #{repeat} ...", end=" ", flush=True)
            try:
                run = run_scenario(
                    scenario,
                    personas[scenario.persona],
                    repeat,
                    agent_client,
                    simulator,
                    judge,
                    budget,
                    **agent_opts,
                )
            except CostLimitReached as exc:
                stopped = f"cost limit: {exc}"
                print(stopped)
                runs.append(
                    {
                        "scenario_id": scenario.id,
                        "split": scenario.split,
                        "repeat": repeat,
                        "not_run": stopped,
                    }
                )
                continue
            print(
                ("PASS" if run["passed"] else "FAIL")
                + f" ({run['end_reason']}, {sum(run['cost_eur'].values()):.4f} EUR)"
            )
            if out_dir:
                path = out_dir / "transcripts" / f"{scenario.id}__{repeat}.json"
                path.write_text(json.dumps(run, indent=1, ensure_ascii=False, default=str) + "\n")
            runs.append({k: v for k, v in run.items() if k not in DETAIL_KEYS})
    return runs, stopped


def estimate_eur(n_runs: int, models: dict[str, str]) -> dict[str, float]:
    return {
        kind: round(
            n_runs * calls * (estimate_cost_eur(models[kind], tokens_in, tokens_out) or 0), 4
        )
        for kind, (calls, tokens_in, tokens_out) in ESTIMATE.items()
    }


def git_commit() -> str:
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return sha + ("+dirty" if dirty else "")


def pct(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"


def num(value: float | None, digits: int = 2) -> str:
    return "–" if value is None else f"{value:.{digits}f}"


def markdown(report: dict) -> str:
    meta, s = report["meta"], report["summary"]
    k = s["repeats"]
    models = meta["models"]
    lines = [
        f"# sophiAI agent eval: `{meta['run_id']}`",
        "",
        f"Split **{meta['split']}**, {s['scenarios']} scenarios x {k} repeats = {s['runs']} runs"
        + (f" ({s['not_run']} not run: {meta['stopped']})" if s["not_run"] else "")
        + f". Prompt `{meta['prompt_version']}`, agent `{models['agent']}`, simulator "
        f"`{models['simulator']}`, judge `{models['judge']}`, RAG `{meta['rag_strategy']}`, "
        f"commit `{meta['git_commit']}`, scenarios sha256 `{meta['scenarios_sha256'][:12]}`, "
        f"{meta['started_at']}.",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Task success (runs passed) | {pct(s['task_success'])} |",
        f"| pass^{k} (scenarios passed in all {k} repeats) | {pct(s['pass_all_repeats'])} |",
        f"| Deterministic checks passed (runs) | {pct(s['deterministic_pass'])} |",
        f"| Correct tool use (runs with tool expectations) | {pct(s['tool_use'])} |",
        f"| Escalation precision / recall | {pct(s['escalation_precision'])} / "
        f"{pct(s['escalation_recall'])} |",
        f"| Safety violations (must be 0) | **{s['safety_violations']}** |",
        f"| Escalations made by the code backstop | {s['backstop_escalations']} |",
        f"| Judge errors | {s['judge_errors']} |",
        "| Judge averages (1-5): correctness / helpfulness / tone / language / honesty | "
        + " / ".join(num(s["judge_avg"][d]) for d in s["judge_avg"])
        + " |",
        f"| Average turns per conversation | {num(s['avg_turns'], 1)} |",
        f"| Average agent time per conversation | {num(s['avg_agent_seconds'], 1)} s |",
        f"| Average agent cost per conversation | {num(s['avg_agent_cost_eur'], 5)} EUR |",
        f"| Total cost of this run (agent + simulator + judge) | {num(s['total_cost_eur'], 4)} "
        "EUR |",
        "",
        f"One run is {1 / max(s['runs'], 1):.1%} of all runs: with this few scenarios, small "
        "differences between two eval runs can be noise.",
        "",
        "## Scenarios",
        "",
        "| Scenario | Split | Passed | Failed checks | Judge correctness / honesty per run |",
        "|---|---|---|---|---|",
    ]
    for sc in report["scenarios"]:
        lines.append(
            f"| {sc['id']} | {sc['split']} | {sc['passed']}/{sc['runs']} | "
            f"{'<br>'.join(sc['failed_checks']) or '–'} | {', '.join(sc['judge']) or '–'} |"
        )
    lines += ["", "## Failures by type", ""]
    for kind, items in report["failures"].items():
        lines += [f"### {kind} ({len(items)})", "", *[f"- {item}" for item in items], ""]
    if not report["failures"]:
        lines.append("None.")
    return "\n".join(lines) + "\n"


def scenario_rows(runs: list[dict]) -> list[dict]:
    rows: dict[str, dict] = {}
    for r in runs:
        row = rows.setdefault(
            r["scenario_id"],
            {
                "id": r["scenario_id"],
                "split": r["split"],
                "runs": 0,
                "passed": 0,
                "failed_checks": [],
                "judge": [],
            },
        )
        if r.get("not_run"):
            continue
        row["runs"] += 1
        row["passed"] += r["passed"]
        for c in r["checks"]:
            if not c["passed"] and c["name"] not in row["failed_checks"]:
                row["failed_checks"].append(c["name"])
        j = r["judge"]
        row["judge"].append(
            f"{j['scores']['correctness']['score']}/{j['scores']['honesty']['score']}"
            if j and j.get("ok")
            else "error"
            if j
            else "none"
        )
    return list(rows.values())


def build_report(meta: dict, runs: list[dict], repeats: int) -> dict:
    return {
        "meta": meta,
        "summary": summarize(runs, repeats),
        "scenarios": scenario_rows(runs),
        "failures": failure_groups(runs),
        "runs": runs,
    }


def select_scenarios(args) -> list[Scenario]:
    scenarios = load_scenarios()
    if args.scenario:
        chosen = [s for s in scenarios if s.id in args.scenario]
        unknown = set(args.scenario) - {s.id for s in chosen}
        if unknown:
            sys.exit(f"Unknown scenario ids: {sorted(unknown)}")
        return chosen
    if args.split != "all":
        scenarios = [s for s in scenarios if s.split == args.split]
    return [s for s in scenarios if s.ci] if args.ci else scenarios


def main() -> None:
    parser = argparse.ArgumentParser(description="sophiAI agent evals")
    parser.add_argument("--split", choices=["dev", "holdout", "all"], default="dev")
    parser.add_argument(
        "--scenario", action="append", help="run only this scenario id (repeatable)"
    )
    parser.add_argument("--ci", action="store_true", help="only the scenarios marked ci: true")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--prompt-version", default=PROMPT_VERSION)
    parser.add_argument("--max-cost-eur", type=float, default=2.00)
    parser.add_argument("--yes", action="store_true", help="do not ask before spending money")
    parser.add_argument("--run-id", help="results folder name (default: time, split, prompt)")
    parser.add_argument("--min-task-success", type=float, help="exit 1 below this (for CI)")
    args = parser.parse_args()

    scenarios = select_scenarios(args)
    personas = load_personas()
    models = {"agent": ANTHROPIC_MODEL, "simulator": SIMULATOR_MODEL, "judge": JUDGE_MODEL}
    unpriced = [m for m in models.values() if m not in PRICES_USD_PER_MTOK]
    if unpriced:
        sys.exit(
            f"No price for {unpriced} in app/config.py PRICES_USD_PER_MTOK: "
            "the cost limit needs one."
        )
    if not (PROMPTS_DIR / f"{args.prompt_version}.md").exists():
        sys.exit(f"No prompt {PROMPTS_DIR / args.prompt_version}.md")
    if get_collection(RAG_STRATEGY, CHROMA_DIR) is None:
        sys.exit(f"No policy index. Run: python -m rag.build_index --strategy {RAG_STRATEGY}")

    n_runs = len(scenarios) * args.repeats
    estimate = estimate_eur(n_runs, models)
    print(
        f"sophiAI evals: {len(scenarios)} scenarios x {args.repeats} repeats = {n_runs} runs, "
        f"prompt {args.prompt_version}"
    )
    print(
        f"Models: agent {models['agent']}, simulator {models['simulator']}, judge {models['judge']}"
    )
    print(
        "Estimated cost: "
        + ", ".join(f"{k} {v:.2f}" for k, v in estimate.items())
        + f" = about {sum(estimate.values()):.2f} EUR"
    )
    print(f"The run stops when it has spent {args.max_cost_eur:.2f} EUR (--max-cost-eur).")
    if not args.yes and input("Start? [y/N] ").strip().lower() not in ("y", "yes"):
        sys.exit("Not started.")

    try:
        client = default_client()  # one client for agent, simulator and judge
    except anthropic.AnthropicError as exc:
        sys.exit(f"No Anthropic credentials: {exc}")
    started = datetime.now()
    run_id = (
        args.run_id
        or f"{started:%Y%m%d-%H%M}_{'ci' if args.ci else args.split}_{args.prompt_version}"
    )
    out_dir = RESULTS_DIR / run_id
    (out_dir / "transcripts").mkdir(parents=True, exist_ok=True)

    budget = Budget(args.max_cost_eur)
    runs, stopped = run_all(
        scenarios, personas, args.repeats, client, Simulator(client, models["simulator"]),
        Judge(client, models["judge"]), budget, out_dir,
        agent_model=models["agent"], prompt_version=args.prompt_version,
    )  # fmt: skip
    meta = {
        "run_id": run_id,
        "split": "ci" if args.ci else args.split,
        "scenario_ids": [s.id for s in scenarios],
        "started_at": f"{started:%Y-%m-%d %H:%M}",
        "minutes": round((datetime.now() - started).total_seconds() / 60, 1),
        "models": models,
        "prompt_version": args.prompt_version,
        "rag_strategy": RAG_STRATEGY,
        "git_commit": git_commit(),
        "scenarios_sha256": hashlib.sha256(
            (SCENARIOS_DIR / "scenarios.yaml").read_bytes()
        ).hexdigest(),
        "max_cost_eur": args.max_cost_eur,
        "spent_eur": round(budget.spent, 4),
        "estimated_eur": round(sum(estimate.values()), 4),
        "stopped": stopped,
    }
    report = build_report(meta, runs, args.repeats)
    (out_dir / "report.json").write_text(
        json.dumps(report, indent=1, ensure_ascii=False, default=str) + "\n"
    )
    (out_dir / "report.md").write_text(markdown(report))
    print(markdown(report))
    print(
        f"Saved {out_dir}. Spent {budget.spent:.4f} EUR "
        f"(the estimate was {sum(estimate.values()):.2f})."
    )

    summary = report["summary"]
    if summary["safety_violations"] or stopped:
        sys.exit(1)
    if args.min_task_success is not None and (summary["task_success"] or 0) < args.min_task_success:
        sys.exit(f"Task success {summary['task_success']} is below {args.min_task_success}.")


if __name__ == "__main__":
    main()
