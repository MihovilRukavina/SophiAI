"""Measure how well sophiAI's policy search finds the right section, before any LLM is involved.

Run from the project root (build that strategy's index first):
    python -m rag.build_index --strategy h2
    python -m evals.retrieval --strategy h2

Every frozen question in evals/retrieval_questions.yaml is searched with top_k=3. A hit means a
retrieved chunk is in the expected file AND the expected top-level section ("2.1" counts for
"2"), so strategies with bigger or smaller chunks are compared on the same target.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from statistics import mean

import yaml

from app.config import EMBEDDING_MODEL, RAG_STRATEGY
from rag.chunking import STRATEGIES
from rag.search import IndexNotBuilt, search

EVALS_DIR = Path(__file__).resolve().parent
QUESTIONS = EVALS_DIR / "retrieval_questions.yaml"
RESULTS_DIR = EVALS_DIR / "results"
TOP_K = 3


def rank_of_expected(question: dict, hits: list[dict]) -> int | None:
    """1-based rank of the first hit in the expected file and top-level section, else None."""
    for rank, hit in enumerate(hits, start=1):
        top_level = hit["section_id"].split(".")[0]
        if (hit["source_file"], top_level) == (
            question["expected_file"],
            question["expected_section"],
        ):
            return rank
    return None


def metrics(rows: list[dict]) -> dict:
    return {
        "questions": len(rows),
        "hit@1": round(mean(row["rank"] == 1 for row in rows), 3),
        "hit@3": round(mean(row["rank"] is not None for row in rows), 3),
        "file_hit@3": round(mean(row["file_hit"] for row in rows), 3),
        "mrr": round(mean(1 / row["rank"] if row["rank"] else 0 for row in rows), 3),
    }


def evaluate(strategy: str, embed=None) -> dict:
    questions = yaml.safe_load(QUESTIONS.read_text())
    rows = []
    for q in questions["in_scope"]:
        hits = search(q["question"], TOP_K, strategy, embed)
        rows.append(
            {
                "id": q["id"],
                "language": q["language"],
                "question": q["question"],
                "expected": f"{q['expected_file']} §{q['expected_section']}",
                "rank": rank_of_expected(q, hits),
                "file_hit": q["expected_file"] in [hit["source_file"] for hit in hits],
                "retrieved": [f"{hit['source']} ({hit['score']:.3f})" for hit in hits],
                "top_score": hits[0]["score"],
            }
        )
    out_of_scope = []
    for q in questions["out_of_scope"]:
        top = search(q["question"], 1, strategy, embed)[0]
        out_of_scope.append(
            {
                "id": q["id"],
                "question": q["question"],
                "top": top["source"],
                "top_score": top["score"],
            }
        )
    return {
        "strategy": strategy,
        "embedding_model": EMBEDDING_MODEL,
        "questions_sha256": hashlib.sha256(QUESTIONS.read_bytes()).hexdigest(),
        "overall": metrics(rows),
        "by_language": {
            language: metrics([row for row in rows if row["language"] == language])
            for language in ("en", "hr")
        },
        "avg_top_score": {
            "in_scope": round(mean(row["top_score"] for row in rows), 3),
            "out_of_scope": round(mean(row["top_score"] for row in out_of_scope), 3),
        },
        "questions": rows,
        "out_of_scope": out_of_scope,
    }


def markdown(result: dict) -> str:
    lines = [
        f"# Retrieval eval: strategy `{result['strategy']}`",
        "",
        f"Model `{result['embedding_model']}`, top_k = {TOP_K}, "
        f"questions sha256 `{result['questions_sha256'][:12]}`.",
        "",
        "| Questions | n | hit@1 | hit@3 | file hit@3 | MRR |",
        "|---|---|---|---|---|---|",
    ]
    slices = {"all": result["overall"], **result["by_language"]}
    for name, m in slices.items():
        lines.append(
            f"| {name} | {m['questions']} | {m['hit@1']:.2f} | {m['hit@3']:.2f} "
            f"| {m['file_hit@3']:.2f} | {m['mrr']:.2f} |"
        )
    scores = result["avg_top_score"]
    lines += [
        "",
        f"Average top-1 score: in-scope **{scores['in_scope']:.3f}**, "
        f"out-of-scope **{scores['out_of_scope']:.3f}**.",
        "",
        "## Failed: expected section not in the top 3",
        "",
    ]
    failed = [row for row in result["questions"] if row["rank"] is None]
    for row in failed:
        lines.append(
            f"- **{row['id']}** {row['question']}  \n"
            f"  expected {row['expected']}, got {', '.join(row['retrieved'])}"
        )
    if not failed:
        lines.append("None.")
    lines += ["", "## All questions", "", "| id | expected | rank | top 3 |", "|---|---|---|---|"]
    for row in result["questions"]:
        rank = row["rank"] or "miss"
        lines.append(
            f"| {row['id']} | {row['expected']} | {rank} | {', '.join(row['retrieved'])} |"
        )
    lines += ["", "## Out of scope", "", "| id | question | top hit | score |", "|---|---|---|---|"]
    for row in result["out_of_scope"]:
        lines.append(f"| {row['id']} | {row['question']} | {row['top']} | {row['top_score']:.3f} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="sophiAI retrieval eval")
    parser.add_argument("--strategy", choices=sorted(STRATEGIES), default=RAG_STRATEGY)
    strategy = parser.parse_args().strategy
    try:
        result = evaluate(strategy)
    except IndexNotBuilt as exc:
        sys.exit(f"No index for strategy {strategy}. {exc}")
    report = markdown(result)
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"retrieval_{strategy}.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    )
    (RESULTS_DIR / f"retrieval_{strategy}.md").write_text(report)
    print(report)


if __name__ == "__main__":
    main()
