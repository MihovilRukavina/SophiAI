"""Rebuild the sophiAI policy index from scratch (safe to re-run).

Run from the project root:  python -m rag.build_index --strategy h2
"""

import argparse

from app.config import CHROMA_DIR, EMBEDDING_MODEL, RAG_STRATEGY
from rag.chunking import STRATEGIES
from rag.index import build_index, collection_name


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", choices=sorted(STRATEGIES), default=RAG_STRATEGY)
    strategy = parser.parse_args().strategy

    counts = build_index(strategy)
    print(f"Built {collection_name(strategy)} in {CHROMA_DIR} with {EMBEDDING_MODEL}")
    for source_file, count in counts.items():
        print(f"  {source_file:<24} {count:>3} chunks")
    print(f"  {'total':<24} {counts.total():>3} chunks")


if __name__ == "__main__":
    main()
