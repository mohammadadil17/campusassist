# CampusAssist: Grounded AI Student Services Assistant

CampusAssist answers university student-services questions — attendance rules, exam procedures, fees, placement eligibility, holidays — **only from authorised university documents and student records**, with a citation for every fact.

It is built around one principle: **the language model explains, it never decides.** Retrieval finds the evidence, deterministic code resolves conflicting rules and computes eligibility, and the LLM turns the result into a clear answer. When the sources don't contain an answer, it says so instead of guessing.

```
Q: Am I eligible for the end-semester exam in Data Structures?      (X-Student-Id: S1002)
A: CS201 Data Structures: NOT ELIGIBLE (attendance 78.0%, required >= 80%, rule ATT-MIN-02).
   Shortfall 2.0% is within the condonation limit — you may apply on medical grounds.
   Cited: Circular ACAD-2026-08 §1 p.1 (v1.0, effective 2026-08-01); Academic Regulations §7.3 p.3
   Note: ACAD-2026-08 supersedes ACAD-REG-2024 §7.2 (75%) — precedence step 2.
```

---

## Features

| Capability | How |
|---|---|
| **Grounded answers with citations** | Every factual answer cites document, section, page, version and effective date |
| **No fabrication** | Unanswerable questions return *"I could not find this information in the authorised university sources."* Partial evidence is reported as partial |
| **Version & conflict resolution** | Deterministic source-precedence policy: applicability (dates, programme, batch) → explicit supersession → authority level → recency → unresolved conflicts flagged with both sources cited |
| **Upcoming changes** | Documents not yet in force are excluded from the answer but surfaced as upcoming changes |
| **Deterministic eligibility tools** | Attendance, exam eligibility, supplementary eligibility, placement eligibility and *what-if* scenarios computed in Python over SQLite. Every threshold comes from a rule registry linked to a cited clause |
| **Multi-step questions** | e.g. *"I failed Data Structures. If I pass the supplementary, will I be eligible for placement?"* — combines several tools and states its assumptions |
| **Privacy & authorisation** | Identity only from the `X-Student-Id` header (student ID or roll number, e.g. `S1001` or `23/CSE/01`); requests for another student's data (by ID, name or "my friend's…") are refused |
| **Prompt-injection defence** | Document text is treated as untrusted data; instruction-like lines are stripped before reaching the model and logged |
| **Live ingestion** | `POST /ingest` adds PDF, DOCX, TXT/MD or image documents while the system is running — searchable immediately, no restart |
| **OCR** | Scanned PDFs and images via Tesseract, with OpenCV preprocessing that removes table grid lines so table rows survive OCR |
| **Two-stage retrieval** | Bi-encoder recall (ChromaDB) + cross-encoder re-ranking for precision; the re-ranker score also drives abstention |
| **Auditability** | Every response has a `trace_id`; the audit record lists sources retrieved, tools invoked with inputs/outputs, rules applied, conflicts, model, tokens and latency |
| **Evaluation** | Automated harness with exact-match scoring and a retrieval A/B comparison |

---

## Architecture

```
 Streamlit UI ──HTTP──▶ FastAPI  (/ask  /ingest  /health  /audit/{id}  /sources)
                           │
                           ▼
                 LangGraph workflow (single StateGraph)

   guard ──▶ classify ─┬─▶ retrieve ──▶ answer_rag ─────┐
  (authz)              │   vector search → re-rank      │
                       │   → precedence filter          ├──▶ finalize ──▶ audit log
                       └─▶ run_tools ──▶ answer_calc ───┘
                           deterministic eligibility
                           + rule registry
                           │                       │
                     ChromaDB (persistent)    SQLite: students, courses, attendance,
                     chunks + doc metadata    results, rule_registry, sources, audit_log
```

**Tech stack:** Python 3.12 · FastAPI + Pydantic v2 · LangGraph · ChromaDB · SQLite · sentence-transformers (`all-MiniLM-L6-v2`, `ms-marco-MiniLM-L-6-v2` cross-encoder) · Ollama (`qwen2.5:7b-instruct`, local) · Tesseract OCR + OpenCV · Streamlit · Docker Compose

### Design decisions

- **One workflow, not multiple agents.** Only one step needs an LLM decision (routing a personal question); everything else is deterministic. A supervisor with specialist agents would add LLM calls, latency and failure modes without meeting any extra requirement. Average: **1.36 LLM calls per question**.
- **The LLM is used for exactly three things:** routing personal questions (skipped entirely when the question has no first-person reference), writing an answer from retrieved evidence, and explaining tool results. It never computes numbers, decides eligibility or chooses between conflicting sources.
- **Precedence is code** ([`backend/core/precedence.py`](backend/core/precedence.py)). The same resolver handles conflicts between document chunks and between registry rules. The model may *flag* that two chunks disagree; a deterministic value-extraction check backs it up, and the policy decides the winner.
- **Thresholds live in a rule registry**, each row linked to `source_doc_id` + `source_section`. If a newly ingested circular supersedes a rule's clause, the tool stops using it immediately and reports "superseded, no replacement registered" rather than applying a stale value. New thresholds can be registered in the same `/ingest` call.
- **Structured LLM output** via JSON-schema constrained decoding with validation, retries and deterministic fallbacks. A `MOCK_LLM=true` mode runs the whole pipeline without a model.
- **Grounding guards:** the model must quote the evidence lines it relies on, uncited answers are never returned, and identical chunks from duplicate uploads are de-duplicated so a document never "conflicts" with its own copy.

---

## Results

Automated evaluation, exact-match scoring (no LLM-as-judge), local `qwen2.5:7b-instruct`.

| Metric | Core set (26 q) | Extended set (50 q) |
|---|---|---|
| Answer correctness | 100% | 94% |
| Citation accuracy | 100% | 89.5% |
| Abstention accuracy | 100% | 98% |
| Tool-result correctness | 100% | 100% |
| Retrieval hit rate | 100% | 100% |
| Unauthorised-access refusal | 100% | 100% |
| Latency p50 / p95 | 6.0 s / 17 s | 5.7 s / 21 s |

**Retrieval comparison** (no LLM, core set):

| Configuration | Recall@6 | Precision@6 | Abstention |
|---|---|---|---|
| Vector search, distance ≤ 0.65 | 100% | 48.3% | 100% |
| Vector search, distance ≤ 0.75 | 100% | 48.3% | 0% |
| **Vector search + cross-encoder re-rank** | **100%** | **54.2%** | **100%** |

Re-ranking raised precision while allowing a much wider recall gate, which vector search alone cannot do without breaking abstention. Full reports: [`docs/EVALUATION.md`](docs/EVALUATION.md), [`docs/EVALUATION_50.md`](docs/EVALUATION_50.md).

---

## Getting started

### Docker (recommended)

Ollama runs on the host:

```bash
ollama pull qwen2.5:7b-instruct
docker compose up --build          # API → http://localhost:8000   UI → http://localhost:8501
```

On first start the container initialises the database, seeds the rule registry, loads the synthetic students and indexes the documents. `./data` is mounted, so the database and vector index persist across restarts. No Ollama available? `MOCK_LLM=true docker compose up --build`.

### Local

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
brew install tesseract                                   # or: apt install tesseract-ocr
.venv/bin/python scripts/seed_rules.py                   # schema + rule registry
.venv/bin/python scripts/load_students.py --dir data/synthetic_students
.venv/bin/python scripts/ingest_all.py                   # skips already-indexed documents
.venv/bin/uvicorn backend.main:app --port 8000
.venv/bin/streamlit run frontend/app.py
```

### Tests and evaluation

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m backend.evaluation.run_eval
EVAL_SET=eval_set_50.json EVAL_REPORT=EVALUATION_50.md EVAL_RESULTS=results_50.json \
  .venv/bin/python -m backend.evaluation.run_eval
```

---

## API

| Endpoint | Purpose |
|---|---|
| `POST /ask` | Ask a question. Header `X-Student-Id` (optional for general questions). Body: `question`, optional `as_of_date` (YYYY-MM-DD) |
| `POST /ingest` | Multipart: `file` + `metadata` JSON (source-register fields). Returns `doc_id`, `chunks_indexed`, `status` |
| `GET /health` | Status of API, vector store, SQLite and LLM |
| `GET /audit/{trace_id}` | Full audit record for one response |
| `GET /sources` | Source register |
| `GET /students/me/summary` | The logged-in student's own records (from the header) |

```bash
curl -s -X POST localhost:8000/ask -H 'Content-Type: application/json' \
  -d '{"question":"What is the minimum attendance required to appear for end-semester exams?"}'

curl -s -X POST localhost:8000/ask -H 'Content-Type: application/json' -H 'X-Student-Id: S1003' \
  -d '{"question":"I failed Data Structures. If I pass the supplementary, will I be eligible for placement?"}'

curl -s -X POST localhost:8000/ingest -F file=@notice.pdf -F 'metadata={"doc_id":"ACAD-2026-12",
  "title":"Attendance circular","issuer":"Dean (Academics)","authority_level":2,"doc_type":"circular",
  "version":"1.0","effective_from":"2026-12-01","supersedes":"ACAD-2026-08","scope_programmes":"ALL",
  "scope_batches":"ALL","rules":[{"rule_id":"ATT-MIN-03","description":"Minimum attendance 85%",
  "parameter":"min_attendance_pct","operator":">=","value":"85","effective_from":"2026-12-01","source_section":"1"}]}'
```

Answer types: `retrieved_fact`, `calculated`, `not_found`, `clarification_needed`, `refused`, `conflict_flagged`. Sample responses and audit records: [`docs/SAMPLES.md`](docs/SAMPLES.md).

---

## Data

- **Documents** ([`data/documents`](data/documents), register [`data/source_register.csv`](data/source_register.csv)): a sample corpus for a fictional institute, designed to exercise every precedence rule — a base regulation, a circular that supersedes one clause (75% → 80% attendance), a lower-authority department notice and FAQ that conflict, an FAQ containing a prompt-injection line, fee and grading tables, a not-yet-effective circular, and two equal-authority notices that conflict unresolvably. Replace them with any university's public documents; no code change is needed.
- **Students:** 35 synthetic students across 2 programmes, 2 batches and 7 courses, generated by a local LLM with JSON-schema enforcement plus deterministic edge cases (attendance exactly at and one class below the threshold, marks just below the pass mark, absent, detained, multiple backlogs, CGPA exactly at the placement cut-off). See [`docs/DATA_CARD.md`](docs/DATA_CARD.md).
- **Loading other student data:** `python scripts/load_students.py --dir <folder>` validates and loads CSVs in the same schema.

---

## Project structure

```
backend/
  main.py              FastAPI app
  api/schemas.py       Pydantic request/response models
  core/                config, LangGraph workflow, precedence engine, LLM client, audit service
  ingestion/           extraction (PDF, DOCX, images + OCR), section-aware chunking, pipeline
  retrieval/           ChromaDB search + cross-encoder re-ranking
  tools/               rule registry lookup, deterministic student tools
  database/            SQLite schema
  evaluation/          eval sets, runner, results
frontend/app.py        Streamlit UI
scripts/               document builder, rule seeding, data generation/validation/loading, ingestion
tests/                 unit and pipeline tests
docs/                  design notes, data card, evaluation reports, sample audit records
```

---

## Limitations and future work

- Conflict *detection* between documents combines model judgement with a value-extraction check; *resolution* is fully deterministic. A 7B model can still miss subtle disagreements.
- Comparing many table rows (e.g. *"are two holidays on the same day?"*) is beyond the local 7B model even when retrieval finds the right rows; a larger model would help.
- OCR quality depends on the scan; heavily degraded cells may be misread.
- What-if placement assumes CGPA stays unchanged after passing a supplementary (stated in the answer).
- Rules from newly ingested documents become machine-usable only when supplied in the `rules` metadata — deliberate, to keep thresholds auditable.
- Latency is dominated by the local LLM (~5–6 s per call).
