"""FastAPI app implementing the Section 6 API contract."""
from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile

from backend.api.schemas import AskRequest, AskResponse, IngestResponse
from backend.core import config, llm, precedence, service
from backend.database.db import connection, init_db
from backend.ingestion.pipeline import ingest_document
from backend.retrieval import retriever
from backend.tools.student_tools import get_academic_summary

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("api")

app = FastAPI(title="NIT-B Student Services Assistant", version="1.0.0")


@app.on_event("startup")
def _startup() -> None:
    init_db()
    retriever.get_collection()  # warm the embedding model so the first question is not slow
    log.info("ready: model=%s mock=%s chunks=%s", config.LLM_MODEL, config.MOCK_LLM, retriever.count())


def _sid(x_student_id: str | None) -> str | None:
    """Identity from the header only. Accepts a student ID (S1001) or a roll number (23/CSE/01)."""
    sid = (x_student_id or "").strip().upper()
    if not sid:
        return None
    with connection() as conn:
        row = conn.execute("SELECT student_id FROM students WHERE UPPER(roll_number) = ?", (sid,)).fetchone()
    return row[0] if row else sid


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest, x_student_id: str | None = Header(default=None)):
    return service.ask(req.question, _sid(x_student_id), req.as_of_date)


@app.post("/ingest", response_model=IngestResponse)
async def ingest(file: UploadFile = File(...), metadata: str = Form(...)):
    try:
        meta = json.loads(metadata)
    except json.JSONDecodeError as exc:
        raise HTTPException(422, f"metadata must be JSON: {exc}")
    if not isinstance(meta, dict) or not meta.get("doc_id"):
        raise HTTPException(422, "metadata must be an object with at least doc_id")
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe = Path(file.filename or "upload").name
    dest = config.UPLOAD_DIR / f"{meta['doc_id']}__{safe}"
    with dest.open("wb") as fh:
        shutil.copyfileobj(file.file, fh)
    try:
        return ingest_document(dest, meta)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.get("/health")
def health():
    comps = {"api": "ok"}
    try:
        comps["vector_store"] = "ok" if retriever.health() else "down"
        chunks = retriever.count()
    except Exception as exc:
        comps["vector_store"], chunks = f"down: {exc}", 0
    try:
        with connection() as conn:
            students = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            rules = conn.execute("SELECT COUNT(*) FROM rule_registry").fetchone()[0]
        comps["sqlite"] = "ok"
    except Exception as exc:
        comps["sqlite"], students, rules = f"down: {exc}", 0, 0
    l = llm.health()
    comps["llm"] = ("mock" if l.get("mode") == "mock" else "ok") if l.get("ok") else "down"
    status = "ok" if all(v in ("ok", "mock") for v in comps.values()) else "degraded"
    return {"status": status, "components": comps, "chunks_indexed": chunks, "students": students,
            "rules": rules, "model": config.LLM_MODEL, "mock_llm": config.MOCK_LLM}


@app.get("/audit/{trace_id}")
def audit(trace_id: str):
    rec = service.get_audit(trace_id)
    if not rec:
        raise HTTPException(404, "trace_id not found")
    return rec


@app.get("/sources")
def sources():
    with connection() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY authority_level, effective_from")]


@app.get("/rules")
def rules():
    with connection() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM rule_registry ORDER BY parameter, effective_from")]


@app.get("/students/me/summary")
def my_summary(x_student_id: str | None = Header(default=None), as_of_date: str | None = Query(default=None)):
    sid = _sid(x_student_id)
    if not sid:
        raise HTTPException(401, "Log in (X-Student-Id header) to view your records.")
    out = get_academic_summary(sid, as_of_date or precedence.today())
    if "error" in out:
        raise HTTPException(404, out["error"])
    return out


@app.get("/config")
def ui_config():
    return {"institution_name": config.INSTITUTION_NAME}


@app.get("/students/{student_id}/summary")
def student_summary(student_id: str, x_student_id: str | None = Header(default=None),
                    as_of_date: str | None = Query(default=None)):
    sid = _sid(x_student_id)
    if not sid or sid != student_id.upper():
        raise HTTPException(403, "You can only view your own records (X-Student-Id must match).")
    out = get_academic_summary(sid, as_of_date or precedence.today())
    if "error" in out:
        raise HTTPException(404, out["error"])
    return out
