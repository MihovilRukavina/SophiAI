"""rag_search: the sophiAI read tool that finds policy sections for a question."""

from pydantic import Field

from app.config import RAG_MIN_SCORE
from rag.search import IndexNotBuilt, search
from tools.context import ToolContext, ToolInput, error


class RagSearchArgs(ToolInput):
    query: str = Field(
        min_length=3,
        max_length=300,
        description="The customer's question or the topic to look up, in English or Croatian.",
    )
    top_k: int = Field(default=3, ge=1, le=5, description="How many sections to return (1-5).")


def rag_search(ctx: ToolContext, args: RagSearchArgs) -> dict:
    try:
        results = search(args.query, args.top_k)
    except IndexNotBuilt:
        return error(
            "index_not_built",
            "Policy search is not available right now. Do not answer policy questions from "
            "memory; offer to hand the conversation to a human agent.",
        )
    # Results come best first. Below the threshold the agent should not answer from them alone.
    low_confidence = not results or results[0]["score"] < RAG_MIN_SCORE
    return {"ok": True, "low_confidence": low_confidence, "results": results}
