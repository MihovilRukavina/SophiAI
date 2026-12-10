"""Build the sophiAI policy index: chunk every policy file, embed the chunks, store them in Chroma.

Each chunking strategy gets its own collection (policies_h2, ...), so strategies can be
compared side by side on the same questions.
"""

from collections import Counter
from collections.abc import Callable
from functools import cache
from pathlib import Path

from app.config import CHROMA_DIR, DATA_DIR, EMBEDDING_MODEL
from rag.chunking import STRATEGIES

POLICY_DIR = DATA_DIR / "policies"

# Texts in, one vector per text out. Tests inject a tiny fake one, so they never load a model.
Embedder = Callable[[list[str]], list[list[float]]]


@cache
def model_embedder() -> Embedder:
    """The real multilingual model, loaded once on first use (several hundred MB)."""
    from sentence_transformers import SentenceTransformer  # imports torch: keep it lazy

    model = SentenceTransformer(EMBEDDING_MODEL)
    return lambda texts: model.encode(texts, normalize_embeddings=True).tolist()


def open_client(chroma_dir: Path):
    import chromadb  # imported here so importing the sophiAI tools stays fast
    from chromadb.config import Settings

    settings = Settings(anonymized_telemetry=False)
    return chromadb.PersistentClient(path=str(chroma_dir), settings=settings)


def collection_name(strategy: str) -> str:
    return f"policies_{strategy}"


def get_collection(strategy: str, chroma_dir: Path):
    """The collection for this strategy, or None if it has not been built yet."""
    client = open_client(chroma_dir)
    name = collection_name(strategy)
    if name not in [collection.name for collection in client.list_collections()]:
        return None
    return client.get_collection(name, embedding_function=None)


def build_index(
    strategy: str, embed: Embedder | None = None, chroma_dir: Path = CHROMA_DIR
) -> Counter:
    """Rebuild this strategy's collection from scratch. Returns the chunk count per file."""
    chunk = STRATEGIES[strategy]
    chunks = [c for path in sorted(POLICY_DIR.glob("*.md")) for c in chunk(path)]
    client = open_client(chroma_dir)
    if get_collection(strategy, chroma_dir) is not None:
        client.delete_collection(collection_name(strategy))
    collection = client.create_collection(
        collection_name(strategy),
        embedding_function=None,  # we pass our own vectors
        configuration={"hnsw": {"space": "cosine"}},
    )
    collection.add(
        ids=[c.chunk_id for c in chunks],
        documents=[c.text for c in chunks],
        embeddings=(embed or model_embedder())([c.text for c in chunks]),
        metadatas=[
            {
                "source_file": c.source_file,
                "section_id": c.section_id,
                "section_title": c.section_title,
            }
            for c in chunks
        ],
    )
    return Counter(c.source_file for c in chunks)
