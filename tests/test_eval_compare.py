from evals.compare import compare, flips
from evals.scoring import summarize


def report(run_id: str, results: dict[str, tuple[int, int]]) -> dict:
    return {
        "meta": {
            "run_id": run_id, "prompt_version": run_id, "split": "dev", "git_commit": "abc",
            "scenarios_sha256": "same",
        },
        "summary": summarize([], repeats=3),
        "scenarios": [{"id": sid, "passed": p, "runs": n} for sid, (p, n) in results.items()],
    }  # fmt: skip


def test_flipped_scenarios_are_detected():
    a = report(
        "system_v1", {"s1": (3, 3), "s2": (1, 3), "s3": (3, 3), "s4": (0, 3), "only_a": (3, 3)}
    )
    b = report(
        "system_v2", {"s1": (2, 3), "s2": (3, 3), "s3": (3, 3), "s4": (2, 3), "only_b": (0, 3)}
    )

    worse, better = flips(a, b)
    assert worse == ["s1: 3/3 -> 2/3"]
    assert better == ["s2: 1/3 -> 3/3"]  # s4 improved but still fails a repeat: not a flip

    text = compare(a, b)
    assert "## Pass -> fail (1)" in text and "## Fail -> pass (1)" in text
    assert "Warning" not in text
