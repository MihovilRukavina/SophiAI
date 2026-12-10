import pytest

from app.config import RAG_STRATEGY
from rag.index import build_index, get_collection
from rag.search import search


def test_building_twice_gives_the_same_chunks(tmp_path, embed):
    first = build_index("h2", embed=embed, chroma_dir=tmp_path)
    second = build_index("h2", embed=embed, chroma_dir=tmp_path)
    assert first == second
    assert get_collection("h2", tmp_path).count() == first.total() == 25


def test_search_returns_top_k_with_metadata(policy_index, embed):
    hits = search("roaming outside the EU", 4, "h2", embed=embed, chroma_dir=policy_index)
    assert len(hits) == 4
    for hit in hits:
        assert set(hit) == {
            "source", "source_file", "section_id", "section_title", "text", "score",
        }  # fmt: skip
        assert hit["source"] == f"{hit['source_file']} §{hit['section_id']}"
    assert [hit["score"] for hit in hits] == sorted([hit["score"] for hit in hits], reverse=True)


def test_exact_words_of_a_section_rank_it_first(policy_index, embed):
    # Copied word for word from roaming-policy.md §3.2.
    query = "The pack only covers data used after it is activated."
    best = search(query, 3, "h2", embed=embed, chroma_dir=policy_index)[0]
    assert best["source"] == "roaming-policy.md §3"
    assert best["section_title"] == "Balkan Roaming Pack"


@pytest.mark.slow
def test_real_model_finds_roaming_for_a_croatian_question(tmp_path):
    """Downloads the real embedding model on first run. Run with: pytest -m slow"""
    build_index(RAG_STRATEGY, chroma_dir=tmp_path)
    hits = search("Koliko košta mobilni internet u Srbiji?", top_k=3, chroma_dir=tmp_path)
    assert "roaming-policy.md" in [hit["source_file"] for hit in hits]
