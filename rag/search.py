"""Semantic search over the sophiAI policy index (build it first: python -m rag.build_index)."""

from pathlib import Path

from app.config import CHROMA_DIR, RAG_STRATEGY
from rag.index import Embedder, get_collection, model_embedder


class IndexNotBuilt(Exception):
    pass


def search(
    query: str,
    top_k: int = 3,
    strategy: str = RAG_STRATEGY,
    embed: Embedder | None = None,
    chroma_dir: Path = CHROMA_DIR,
) -> list[dict]:
    """The top_k policy chunks for the query, best first."""
    collection = get_collection(strategy, chroma_dir)
    if collection is None:  # checked first, so a missing index never loads the model
        raise IndexNotBuilt(f"Run: python -m rag.build_index --strategy {strategy}")
    vector = (embed or model_embedder())([query])[0]
    found = collection.query(query_embeddings=[vector], n_results=top_k)
    return [
        {
            "source": f"{meta['source_file']} §{meta['section_id']}",
            **meta,  # source_file, section_id, section_title
            "text": text,
            "score": round(1 - distance, 3),  # Chroma's cosine distance is 1 - similarity
        }
        for meta, text, distance in zip(
            found["metadatas"][0], found["documents"][0], found["distances"][0]
        )
    ]
