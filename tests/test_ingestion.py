"""Tests for section-aware chunking, ingestion and retrieval (uses temp Chroma/SQLite)."""
import pytest

from backend.core import config
from backend.database import db
from backend.ingestion.chunker import chunk_pages, detect_heading
from backend.retrieval import retriever

SAMPLE = """Test Institute Academic Rules
Issued by the Dean.
7 Attendance
7.1 Computation of Attendance
Attendance is computed separately for every course registered by the student.
7.2 Minimum Attendance
A student must have a minimum attendance of 75 percent in each course to appear in the end semester examination.
\f7.3 Condonation
A shortfall of up to 10 percent may be condoned on medical grounds by the Dean.
9 Supplementary Examination
9.1 Eligibility
Students whose result is FAIL or ABSENT may appear in the supplementary examination.
9.2 Procedure
1. Apply on the ERP portal within 10 days of the declaration of results.
2. Pay the fee as per the Fee Notice.
3. Download the hall ticket.
"""

META = {
    "doc_id": "TEST-REG-01", "title": "Test Academic Regulations", "issuer": "Dean",
    "authority_level": "1", "doc_type": "Regulation", "version": "1.0",
    "effective_from": "2024-07-01", "effective_to": "", "supersedes": "",
    "scope_programmes": "", "scope_batches": "ALL", "provenance": "test", "retrieved_on": "2026-12-21",
    "synthetic": "Y",
}


@pytest.fixture()
def tmp_store(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHROMA_DIR", tmp_path / "chroma")
    monkeypatch.setattr(config, "COLLECTION_NAME", "test_docs")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    retriever.reset_cache()
    db.init_db()
    yield tmp_path
    retriever.reset_cache()


def test_heading_detection():
    assert detect_heading("7.2 Minimum Attendance") == ("7.2", "Minimum Attendance")
    assert detect_heading("Section 3: Fees")[0] == "3"
    assert detect_heading("Clause 7.2 Minimum attendance")[0] == "7.2"
    # numbered procedure step inside 9.2 is not a heading
    assert detect_heading("1. Apply on the ERP portal within 10 days.", "9.2") is None
    assert detect_heading("the student shall attend", None) is None


def test_chunker_sections_and_pages():
    pages = [(i + 1, p) for i, p in enumerate(SAMPLE.split("\f"))]
    chunks = chunk_pages(pages, title="T")
    secs = {c.section: c for c in chunks}
    assert {"Preamble", "7.1", "7.2", "7.3", "9.1", "9.2"} <= set(secs)
    assert "75 percent" in secs["7.2"].raw_text and "Condon" not in secs["7.2"].raw_text
    assert secs["7.3"].page == 2 and secs["7.2"].page == 1
    assert "Download the hall ticket" in secs["9.2"].raw_text
    assert secs["7.2"].text.startswith("[T | section 7.2 Minimum Attendance]")


def test_long_section_split_with_overlap():
    body = " ".join(f"word{i}" for i in range(600))
    chunks = chunk_pages([(1, "3.1 Long Section\n" + body)], size=500, overlap=100)
    assert len(chunks) > 1 and all(c.section == "3.1" for c in chunks)
    assert all(len(c.raw_text) <= 500 for c in chunks)


def test_metadata_validation():
    from backend.ingestion.pipeline import validate_metadata
    m = validate_metadata(META)
    assert m.authority_level == 1 and m.doc_type == "regulation" and m.effective_to is None
    assert m.scope_programmes == "ALL"
    with pytest.raises(ValueError):
        validate_metadata({**META, "authority_level": 9})
    with pytest.raises(ValueError):
        validate_metadata({**META, "effective_from": "01/07/2024"})


def test_ingest_search_and_reingest(tmp_store):
    from backend.ingestion.pipeline import ingest_document
    f = tmp_store / "reg.txt"
    f.write_text(SAMPLE)
    rules = [{"rule_id": "T-ATT-01", "parameter": "min_attendance_pct", "operator": ">=",
              "value": 75, "effective_from": "2024-07-01", "source_section": "7.2"}]
    r1 = ingest_document(f, {**META, "rules": rules})
    assert r1["status"] == "ingested" and r1["chunks_indexed"] > 0
    n = retriever.count()

    hits = retriever.search("minimum attendance required for end semester exam", top_k=3)
    top = hits[0]
    assert top["doc_id"] == "TEST-REG-01" and top["section"] == "7.2" and top["page"] == 1
    for k in ("chunk_id", "text", "distance", "score", "title", "version", "effective_from",
              "effective_to", "authority_level", "doc_type", "issuer", "scope_programmes",
              "scope_batches", "supersedes", "chunk_index"):
        assert k in top
    assert top["chunk_id"].startswith("TEST-REG-01::") and isinstance(top["authority_level"], int)

    r2 = ingest_document(f, META)
    assert r2["status"] == "replaced" and retriever.count() == n

    with db.connection() as conn:
        src = conn.execute("SELECT * FROM sources WHERE doc_id='TEST-REG-01'").fetchone()
        rule = conn.execute("SELECT * FROM rule_registry WHERE rule_id='T-ATT-01'").fetchone()
    assert src["chunks_indexed"] == n and src["file_name"] == "reg.txt"
    assert rule["value"] == "75" and rule["source_doc_id"] == "TEST-REG-01"
    assert retriever.health()
    assert retriever.delete_doc("TEST-REG-01") == n and retriever.count() == 0


def test_bad_inputs(tmp_store):
    from backend.ingestion.pipeline import ingest_document
    bad = tmp_store / "x.xyz"
    bad.write_text("hello")
    with pytest.raises(ValueError):
        ingest_document(bad, META)
    empty = tmp_store / "e.txt"
    empty.write_text("   ")
    with pytest.raises(ValueError):
        ingest_document(empty, META)
