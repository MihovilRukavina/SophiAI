"""Rebuild the sophiAI policy index from scratch (safe to re-run).

Run from the project root:  python -m rag.build_index --strategy h2
--if-missing keeps an existing index (the Docker entrypoint uses it on every start).
"""

import argparse

from app.config import CHROMA_DIR, EMBEDDING_MODEL, RAG_STRATEGY
from rag.chunking import STRATEGIES
from rag.index import build_index, collection_name, get_collection


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", choices=sorted(STRATEGIES), default=RAG_STRATEGY)
    parser.add_argument("--if-missing", action="store_true", help="keep an existing index")
    args = parser.parse_args()
    strategy = args.strategy
    if args.if_missing and get_collection(strategy, CHROMA_DIR) is not None:
        print(f"Kept the existing {collection_name(strategy)} in {CHROMA_DIR}")
        return

    counts = build_index(strategy)
    print(f"Built {collection_name(strategy)} in {CHROMA_DIR} with {EMBEDDING_MODEL}")
    for source_file, count in counts.items():
        print(f"  {source_file:<24} {count:>3} chunks")
    print(f"  {'total':<24} {counts.total():>3} chunks")


if __name__ == "__main__":
    main()
