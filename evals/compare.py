"""Compare two sophiAI eval runs: python -m evals.compare <run_a> <run_b>

Prints the main metrics side by side and the scenarios that flipped. A scenario "passes" when
it passed in every repeat (pass^k), so 2/3 -> 3/3 counts as fail -> pass.
"""

import argparse
import json
import sys

from evals.run import RESULTS_DIR

METRICS = [
    ("task_success", "Task success", "pct"),
    ("pass_all_repeats", "pass^k (all repeats)", "pct"),
    ("deterministic_pass", "Deterministic checks", "pct"),
    ("tool_use", "Correct tool use", "pct"),
    ("escalation_precision", "Escalation precision", "pct"),
    ("escalation_recall", "Escalation recall", "pct"),
    ("safety_violations", "Safety violations", "int"),
    ("backstop_escalations", "Backstop escalations", "int"),
    ("judge_errors", "Judge errors", "int"),
    ("avg_turns", "Average turns", "1f"),
    ("avg_agent_seconds", "Agent seconds / conversation", "1f"),
    ("avg_agent_cost_eur", "Agent EUR / conversation", "5f"),
    ("total_cost_eur", "Total run cost EUR", "4f"),
]


def load(run_id: str) -> dict:
    path = RESULTS_DIR / run_id / "report.json"
    if not path.exists():
        sys.exit(f"No report {path}")
    return json.loads(path.read_text())


def fmt(value, style: str) -> str:
    if value is None:
        return "–"
    if style == "pct":
        return f"{value:.0%}"
    if style == "int":
        return str(value)
    return f"{value:.{style}}"  # e.g. "4f"


def scenario_results(report: dict) -> dict[str, tuple[int, int]]:
    return {s["id"]: (s["passed"], s["runs"]) for s in report["scenarios"] if s["runs"]}


def flips(a: dict, b: dict) -> tuple[list[str], list[str]]:
    """(pass -> fail, fail -> pass), by "passed in every repeat", for scenarios in both runs."""
    ra, rb = scenario_results(a), scenario_results(b)
    worse, better = [], []
    for sid in sorted(ra.keys() & rb.keys()):
        was, now = ra[sid][0] == ra[sid][1], rb[sid][0] == rb[sid][1]
        line = f"{sid}: {ra[sid][0]}/{ra[sid][1]} -> {rb[sid][0]}/{rb[sid][1]}"
        if was and not now:
            worse.append(line)
        elif now and not was:
            better.append(line)
    return worse, better


def judge_rows(a: dict, b: dict) -> list[str]:
    rows = []
    for dim, value_a in a["summary"]["judge_avg"].items():
        value_b = b["summary"]["judge_avg"][dim]
        rows.append(f"| Judge {dim} | {fmt(value_a, '2f')} | {fmt(value_b, '2f')} |")
    return rows


def compare(a: dict, b: dict) -> str:
    ma, mb = a["meta"], b["meta"]
    lines = [
        f"# sophiAI eval: `{ma['run_id']}` vs `{mb['run_id']}`",
        "",
        f"A: prompt `{ma['prompt_version']}`, split {ma['split']}, commit `{ma['git_commit']}`. "
        f"B: prompt `{mb['prompt_version']}`, split {mb['split']}, commit `{mb['git_commit']}`.",
    ]
    if ma["scenarios_sha256"] != mb["scenarios_sha256"]:
        lines.append("**Warning: the scenarios file changed between the two runs.**")
    lines += ["", "| Metric | A | B |", "|---|---|---|"]
    for key, label, style in METRICS:
        value_a, value_b = fmt(a["summary"][key], style), fmt(b["summary"][key], style)
        lines.append(f"| {label} | {value_a} | {value_b} |")
    lines += judge_rows(a, b)
    worse, better = flips(a, b)
    for title, items in (
        (f"Pass -> fail ({len(worse)})", worse),
        (f"Fail -> pass ({len(better)})", better),
    ):
        lines += ["", f"## {title}", "", *([f"- {x}" for x in items] or ["None."])]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare two sophiAI eval runs")
    parser.add_argument("run_a")
    parser.add_argument("run_b")
    args = parser.parse_args()
    print(compare(load(args.run_a), load(args.run_b)))


if __name__ == "__main__":
    main()
