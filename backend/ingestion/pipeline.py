"""Ingestion pipeline: extract -> section-aware chunk -> embed into ChromaDB -> register in SQLite."""
import csv
import logging
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from backend.core import config
from backend.database.db import connection, init_db
from backend.ingestion.chunker import chunk_pages
from backend.ingestion.extract import extract_pages
from backend.ingestion.models import SourceMetadata
from backend.retrieval import retriever

log = logging.getLogger(__name__)

SOURCE_COLUMNS = ["doc_id", "title", "issuer", "authority_level", "doc_type", "version",
                  "effective_from", "effective_to", "supersedes", "scope_programmes",
                  "scope_batches", "provenance", "retrieved_on", "synthetic"]


def validate_metadata(metadata: dict) -> SourceMetadata:
    try:
        return SourceMetadata.model_validate(metadata)
    except ValidationError as exc:
        errs = "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors())
        raise ValueError(f"Invalid document metadata: {errs}") from exc


def _upsert_source(meta: SourceMetadata, file_name: str, n_chunks: int) -> None:
    row = meta.model_dump(include=set(SOURCE_COLUMNS))
    row.update(file_name=file_name, chunks_indexed=n_chunks,
               ingested_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    cols = list(row)
    sql = (f"INSERT INTO sources ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
           f"ON CONFLICT(doc_id) DO UPDATE SET "
           + ", ".join(f"{c}=excluded.{c}" for c in cols if c != "doc_id"))
    with connection() as conn:
        conn.execute(sql, [row[c] for c in cols])


def _insert_rules(meta: SourceMetadata) -> int:
    if not meta.rules:
        return 0
    with connection() as conn:
        for r in meta.rules:
            d = r.model_dump()
            d["source_doc_id"] = d["source_doc_id"] or meta.doc_id
            d["description"] = d["description"] or f"{d['parameter']} {d['operator']} {d['value']}"
            cols = list(d)
            conn.execute(f"INSERT OR REPLACE INTO rule_registry ({', '.join(cols)}) "
                         f"VALUES ({', '.join('?' * len(cols))})", [d[c] for c in cols])
    log.info("Inserted %d rule(s) from %s", len(meta.rules), meta.doc_id)
    return len(meta.rules)


def ingest_document(file_path, metadata: dict) -> dict:
    """Ingest one document. Returns {"doc_id", "chunks_indexed", "status"}. Raises ValueError."""
    path = Path(file_path)
    meta = validate_metadata(metadata)
    pages = extract_pages(path)
    if not pages:
        raise ValueError(f"No extractable text in {path.name}")
    chunks = chunk_pages(pages, title=meta.title)
    if not chunks:
        raise ValueError(f"No chunks produced from {path.name}")

    base = meta.chroma_metadata()
    ids, docs, metas = [], [], []
    for c in chunks:
        ids.append(f"{meta.doc_id}::{c.chunk_index}")
        docs.append(c.text)
        metas.append({**base, "page": int(c.page), "section": c.section,
                      "section_title": c.section_title, "chunk_index": int(c.chunk_index),
                      "file_name": path.name})

    init_db()
    removed = retriever.delete_doc(meta.doc_id)
    col = retriever.get_collection()
    batch = 64
    for i in range(0, len(ids), batch):
        col.add(ids=ids[i:i + batch], documents=docs[i:i + batch], metadatas=metas[i:i + batch])
    _upsert_source(meta, path.name, len(chunks))
    n_rules = _insert_rules(meta)
    status = "replaced" if removed else "ingested"
    log.info("%s %s: %d pages, %d chunks (removed %d old), %d rules",
             status, meta.doc_id, len(pages), len(chunks), removed, n_rules)
    return {"doc_id": meta.doc_id, "chunks_indexed": len(chunks), "status": status}


def _already_ingested(doc_id: str) -> bool:
    try:
        with connection() as conn:
            r = conn.execute("SELECT chunks_indexed FROM sources WHERE doc_id=?", (doc_id,)).fetchone()
        return bool(r and r["chunks_indexed"]) and retriever.doc_chunk_count(doc_id) > 0
    except Exception:
        return False


def ingest_all_from_register(csv_path=None, docs_dir=None, skip_existing: bool = True) -> list[dict]:
    """Ingest every row of the source register CSV. Errors are reported per row, not raised."""
    csv_path = Path(csv_path or config.SOURCE_REGISTER_CSV)
    docs_dir = Path(docs_dir or config.DOCS_DIR)
    if not csv_path.exists():
        raise ValueError(f"Source register not found: {csv_path}")
    init_db()
    results = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
        doc_id = row.get("doc_id", "")
        if not doc_id:
            continue
        if skip_existing and _already_ingested(doc_id):
            results.append({"doc_id": doc_id, "chunks_indexed": retriever.doc_chunk_count(doc_id),
                            "status": "skipped"})
            continue
        file_name = row.pop("file_name", "") or f"{doc_id}.pdf"
        try:
            results.append(ingest_document(docs_dir / file_name, row))
        except Exception as exc:
            log.error("Failed to ingest %s: %s", doc_id, exc)
            results.append({"doc_id": doc_id, "chunks_indexed": 0, "status": f"error: {exc}"})
    return results
