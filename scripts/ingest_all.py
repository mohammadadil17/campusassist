"""Ingest every document listed in data/source_register.csv into ChromaDB + SQLite.

Usage: python scripts/ingest_all.py [--force] [--csv PATH] [--docs DIR]
Already-ingested doc_ids are skipped unless --force (Chroma is persistent).
"""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core import config  # noqa: E402
from backend.ingestion.pipeline import ingest_all_from_register  # noqa: E402
from backend.retrieval import retriever  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="re-ingest even if already indexed")
    ap.add_argument("--csv", default=str(config.SOURCE_REGISTER_CSV))
    ap.add_argument("--docs", default=str(config.DOCS_DIR))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    results = ingest_all_from_register(args.csv, args.docs, skip_existing=not args.force)
    errors = 0
    for r in results:
        print(f"{r['doc_id']:<22} {r['status']:<10} chunks={r['chunks_indexed']}")
        errors += r["status"].startswith("error")
    print(f"Total chunks in collection: {retriever.count()}  (errors: {errors})")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
