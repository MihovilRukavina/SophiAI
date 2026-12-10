import json
from functools import partial

from rag.search import search
from tools import rag_search
from tools.registry import TOOLS_BY_NAME, anthropic_tool_definitions, execute_tool


def test_rag_search_is_a_read_tool_in_the_registry():
    tool = TOOLS_BY_NAME["rag_search"]
    assert tool.description and not tool.requires_confirmation
    definition = next(d for d in anthropic_tool_definitions() if d["name"] == "rag_search")
    assert definition["input_schema"]["type"] == "object"
    assert set(definition["input_schema"]["properties"]) == {"query", "top_k"}
    assert "customer_id" not in json.dumps(definition)


def test_tool_returns_cited_results(ctx_for, policy_index, embed, monkeypatch):
    monkeypatch.setattr(
        rag_search, "search", partial(search, strategy="h2", embed=embed, chroma_dir=policy_index)
    )
    result = execute_tool("rag_search", {"query": "eSIM QR code", "top_k": 2}, ctx_for("Marko K."))
    assert result["ok"] and len(result["results"]) == 2
    assert result["results"][0]["source"].startswith("sim-esim-policy.md §")


def test_missing_index_returns_index_not_built(ctx_for, tmp_path, monkeypatch):
    # An empty Chroma dir; the real model is never loaded because the index check comes first.
    monkeypatch.setattr(rag_search, "search", partial(search, chroma_dir=tmp_path / "empty"))
    result = execute_tool("rag_search", {"query": "roaming prices"}, ctx_for("Marko K."))
    assert (result["ok"], result["error_code"]) == (False, "index_not_built")


def test_bad_arguments_are_refused(ctx_for):
    ctx = ctx_for("Marko K.")
    for args in (
        {"query": "hi"},
        {"query": "roaming", "top_k": 6},
        {"query": "x", "customer_id": 1},
    ):
        assert execute_tool("rag_search", args, ctx)["error_code"] == "invalid_arguments", args
