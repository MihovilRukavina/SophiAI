from evals.retrieval import metrics, rank_of_expected


def test_subsection_counts_for_its_top_level_section():
    question = {"expected_file": "roaming-policy.md", "expected_section": "2"}
    hits = [
        {"source_file": "billing-policy.md", "section_id": "2"},
        {"source_file": "roaming-policy.md", "section_id": "2.1"},
    ]
    assert rank_of_expected(question, hits) == 2
    assert rank_of_expected(question, hits[:1]) is None


def test_metrics():
    rows = [{"rank": rank, "file_hit": rank is not None} for rank in (1, 2, None, 3)]
    assert metrics(rows) == {
        "questions": 4,
        "hit@1": 0.25,
        "hit@3": 0.75,
        "file_hit@3": 0.75,
        "mrr": round((1 + 1 / 2 + 0 + 1 / 3) / 4, 3),
    }
