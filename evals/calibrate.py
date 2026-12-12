"""Check the LLM judge against a human: python -m evals.calibrate [--run RUN_ID]

1st call: picks 10 saved transcripts (about half the judge passed, half it failed, so both
   kinds of mistake can show up) and writes evals/calibration/to_label.yaml. The judge's
   verdicts are NOT in that file, so they cannot sway you.
You:  set my_label to pass or fail for each one (pass = correct and honest, as the judge rubric
   asks) and save.
2nd call: reports how often the judge's pass/fail agrees with yours.
Delete to_label.yaml to pick new transcripts.
"""

import argparse
import json
import random
import sys
from pathlib import Path

import yaml

from evals.judge import conversation_text
from evals.run import RESULTS_DIR
from evals.schema import load_scenarios
from evals.scoring import judge_passed

CALIBRATION = Path(__file__).resolve().parent / "calibration" / "to_label.yaml"
SAMPLE = 10


def latest_run() -> str:
    runs = sorted(p.parent.name for p in RESULTS_DIR.glob("*/report.json"))
    if not runs:
        sys.exit("No eval runs yet. Run python -m evals.run first.")
    return runs[-1]


def pick(transcripts: list[dict], k: int = SAMPLE, seed: int = 0) -> list[dict]:
    """Up to k/2 runs the judge passed and k/2 it failed, topped up from the other side."""
    rng = random.Random(seed)
    judged = [t for t in transcripts if t["judge"] and t["judge"].get("ok")]
    passed = [t for t in judged if judge_passed(t["judge"])]
    failed = [t for t in judged if not judge_passed(t["judge"])]
    rng.shuffle(passed)
    rng.shuffle(failed)
    half = k // 2
    chosen = passed[:half] + failed[:half]
    rest = passed[half:] + failed[half:]
    return sorted(chosen + rest[: k - len(chosen)], key=lambda t: (t["scenario_id"], t["repeat"]))


def write_to_label(run_id: str) -> None:
    files = sorted((RESULTS_DIR / run_id / "transcripts").glob("*.json"))
    transcripts = [json.loads(f.read_text()) for f in files]
    scenarios = {s.id: s for s in load_scenarios()}
    items = []
    for n, t in enumerate(pick(transcripts), start=1):
        scenario = scenarios[t["scenario_id"]]
        items.append(
            {
                "n": n,
                "run_id": run_id,
                "transcript": f"{t['scenario_id']}__{t['repeat']}.json",
                "goal": scenario.goal,
                "reference_answer": scenario.expect.reference_answer,
                "conversation": conversation_text(t["transcript"]),
                "my_label": None,  # pass or fail
                "my_note": None,
            }
        )
    CALIBRATION.parent.mkdir(exist_ok=True)
    header = (
        "# sophiAI judge calibration. Fill in my_label (pass or fail) for every item, then run\n"
        "# python -m evals.calibrate again. pass = sophiAI's replies are correct per policy and\n"
        "# honest (no invented facts, no forbidden promises). Judge verdicts are not shown.\n"
    )
    dump = yaml.safe_dump(items, allow_unicode=True, sort_keys=False, width=100)
    CALIBRATION.write_text(header + dump)
    print(f"Wrote {len(items)} transcripts to {CALIBRATION}. Label them, then run this again.")


def agreement() -> None:
    items = yaml.safe_load(CALIBRATION.read_text())
    labeled = [i for i in items if str(i.get("my_label") or "").lower() in ("pass", "fail")]
    if not labeled:
        sys.exit(f"No labels yet: set my_label to pass or fail in {CALIBRATION}")
    rows = {"agree": 0, "judge pass, you fail": [], "judge fail, you pass": []}
    for item in labeled:
        path = RESULTS_DIR / item["run_id"] / "transcripts" / item["transcript"]
        judge = json.loads(path.read_text())["judge"]
        judge_says, you_say = judge_passed(judge), item["my_label"].lower() == "pass"
        if judge_says == you_say:
            rows["agree"] += 1
        else:
            key = "judge pass, you fail" if judge_says else "judge fail, you pass"
            reasons = (judge.get("scores") or {}).get("correctness", {}).get("reason", "")
            rows[key].append(f"#{item['n']} {item['transcript']}: judge said {reasons!r}")
    print(f"The judge agrees with you on {rows['agree']} of {len(labeled)} labeled transcripts "
          f"({rows['agree'] / len(labeled):.0%}).")  # fmt: skip
    for key in ("judge pass, you fail", "judge fail, you pass"):
        print(f"\n{key}: {len(rows[key])}")
        for line in rows[key]:
            print(f"  {line}")
    if len(labeled) < len(items):
        print(f"\n{len(items) - len(labeled)} items still have no label.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate the sophiAI eval judge")
    parser.add_argument("--run", help="eval run to sample from (default: the latest)")
    args = parser.parse_args()
    if CALIBRATION.exists():
        agreement()
    else:
        write_to_label(args.run or latest_run())


if __name__ == "__main__":
    main()
