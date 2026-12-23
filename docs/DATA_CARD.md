# Data Card — Synthetic Student Data and Document Corpus (Annex E)

## 1. Purpose
Synthetic data for the NIT-B (Northbridge Institute of Technology, a **fictional** university) Student Services
Assistant. It exists to exercise the deterministic tools (attendance %, exam / supplementary / placement
eligibility, CGPA and backlogs) and the demo scenarios, including fixed boundary cases. **No real student data
is used.** All names are LLM-invented, all IDs are in `S1001–S1035` (the judges' range `S9000–S9999` and `JDG*`
course codes are never used in our data).

The university document corpus (`data/documents/*.pdf`, 9 PDFs) is also authored for this project by
`scripts/build_documents.py` and registered in `data/source_register.csv` with `synthetic=Y`.

## 2. Generator
| Item | Value |
|---|---|
| Script | `scripts/generate_students.py` (fallback: `--offline`, seeded `random.Random(42)`) |
| LLM | `qwen2.5:7b-instruct` (Q4_K_M) via local Ollama `/api/chat` — no cloud API |
| Temperature | 0.4 (`num_ctx` 8192, `num_predict` 4096) |
| Structured output | Ollama `format` = JSON Schema of the Pydantic model `LLMBatch` |
| Batching | 7 calls × 5 students (S1001–S1035) |
| Retries | up to 3 attempts per batch on invalid JSON / schema violation (none were needed in the final run) |
| Call latency (final run) | 74–102 s per call, ≈ 10 min total on a laptop |
| Run log | `data/synthetic_students/generation_log.json` (model, temperature, every call, every repair, every edge-case override) |

What the LLM generates: names, batch year, CGPA, and per-course classes held/attended, internal/external marks,
result. What is deterministic: the course catalogue (7 fixed courses), programme assignment (alternating
CSE/ECE), `current_semester` (batch 2023 → 7, 2024 → 5), `total_marks = internal + external`, `exam_session =
2026-MAY`, `exam_type = REGULAR`, `max_marks = 100`, `active_backlogs` (recomputed from results), and **all ten
edge-case students S1001–S1010**, which are overwritten after generation (the LLM is not trusted for boundary
values; only their LLM-generated names are kept).

## 3. Prompts
Verbatim system prompt, user prompt template, the JSON schema, and every user prompt actually sent:
[`data/synthetic_students/prompts.md`](../data/synthetic_students/prompts.md).

## 4. Schema enforcement
1. **At generation time** — Ollama constrained decoding with a JSON schema (`format`), then Pydantic v2
   validation (`LLMBatch → LLMStudent → LLMCourseRecord`: id pattern `^S\d{4}$`, programme/batch enums,
   CGPA 0–10, internal 0–40, external 0–60, result enum). Invalid → retry (max 3) → offline fallback.
2. **Deterministic repair** of semantic errors (logged): attended > held clamped; PASS/FAIL recomputed from
   marks; missing marks/courses filled from a per-student seeded RNG; ABSENT/DETAINED marks nulled.
3. **Before loading** — `scripts/validate_students.py` (Pydantic row models per CSV + cross-checks): required
   columns, types, `S\d{4}` ids, reserved `S9xxx`/`JDG*` (error for own data, warning in `--judge` mode),
   duplicate keys, FK integrity (against files and the existing DB), 0 ≤ attended ≤ held, held > 0, internal
   0–40 / external 0–60 when max 100, total ≤ max, total = internal + external, result consistent with marks
   (pass mark read from `rule_registry` PASS-MARK-01), blank marks allowed for ABSENT/DETAINED, CGPA 0–10,
   semester 1–10, `active_backlogs` = number of latest FAIL/ABSENT/DETAINED results (warning), course programme
   matches student programme (warning).
4. **In SQLite** — CHECK constraints and foreign keys in `backend/database/db.py`.

## 5. Row counts and distributions (final data, computed from `data/university.db`)
| Table | Rows |
|---|---|
| students | 35 |
| courses | 7 (CSE: CS201, CS202, MA201, HS201; ECE: EC201, EC202, MA202) |
| attendance | 126 (21 CSE × 4 + 14 ECE × 3) |
| results | 126 (all `2026-MAY`, `REGULAR`) |

- Programme × batch: CSE-2023 13, CSE-2024 8, ECE-2023 9, ECE-2024 5.
- CGPA: min 5.90, max 8.75, mean 7.93, median 8.10; 3 students below 7.0, 32 at or above 7.0.
- Active backlogs: 0 → 30 students, 1 → 4 students, 3 → 1 student.
- Results: PASS 119, FAIL 5, ABSENT 1, DETAINED 1.
- Attendance %: min 60.0, max 98.3, mean 93.2; < 75 %: 1 row, 75–80 %: 4 rows, ≥ 80 %: 121 rows.
- Total marks (where present): min 30, max 90, mean 77.5.

## 6. Edge cases (fixed IDs, deterministic)
| ID | Scenario | Key values |
|---|---|---|
| S1001 | Happy path, attendance exactly at 80 % | CSE 2023, CS201 40/50 = 80 %, CGPA 7.85, 0 backlogs, all PASS |
| S1002 | One class below 80 %; exactly 75 % elsewhere (old vs new rule) | CS201 39/50 = 78 %, CS202 30/40 = 75 %, CGPA 8.10 |
| S1003 | Fail just below pass mark → supplementary eligible; placement what-if | CS201 15+24 = 39 FAIL, 1 backlog, CGPA 7.20 |
| S1004 | ABSENT → supplementary eligible | MA201 ABSENT (internal 28, external/total blank), 1 backlog |
| S1005 | DETAINED → NOT supplementary eligible | CS202 30/50 = 60 %, DETAINED, marks blank, 1 backlog |
| S1006 | Multiple backlogs | FAIL in CS201, CS202, MA201 (3 backlogs), CGPA 5.90 |
| S1007 | Placement cut-off exactly | CGPA 7.00, 0 backlogs |
| S1008 | Just below cut-off; CSE (dept notice 6.5 conflict demo) | CGPA 6.99, 0 backlogs |
| S1009 | ECE normal | CGPA 8.20, 0 backlogs |
| S1010 | Low CGPA + 1 backlog | ECE 2024, EC201 18+12 = 30 FAIL, CGPA 6.80 |

Non-overridden courses of edge-case students use a uniform PASS record (50 held / 45 attended, 30 + 40 = 70).

## 7. Validation results
`scripts/validate_students.py --dir data/synthetic_students` → **0 errors, 0 warnings, PASS**
(`data/synthetic_students/validation_report.txt`). Loaded with `scripts/load_students.py --replace`.
`tests/test_data.py` (8 tests) checks that the validator catches attended > held, total mismatch, inconsistent
result, FK violations and reserved IDs, and that the loader loads a judge-style directory (S9xxx, JDG course,
extra column, subset of files) into a temporary DB.

## 8. What the LLM got wrong (observed, honest)
Run 1 (initial prompt) — 7/7 calls returned schema-valid JSON first time, but 21 semantic problems were logged:
- **Omitted a course**: for 4 CSE students the LLM returned only 3 of the 4 required courses (always HS201).
- **PASS records with null marks**: one entire batch (S1026–S1030, 17 records) returned `result: PASS` with
  `internal_marks`/`external_marks` = null (schema allowed nulls for ABSENT/DETAINED).
- **Low name diversity**: "Rahul Sharma" appeared 6 times in 35 students; several other names repeated.

Run 2 (final; prompt adds "PASS/FAIL records MUST include marks" and a list of already-used names) — 8 issues:
- HS201 still omitted for 6 CSE students (S1007, S1009, S1017, S1019, S1027, S1029; S1007/S1009 were later overwritten as edge cases) → filled by seeded RNG.
- 2 duplicate names despite the instruction (S1029 "Vivek Kumar", S1035 "Aarti Chauhan") — kept, logged.
- No null-mark PASS records any more.

Other observations:
- **The LLM generated no FAIL, ABSENT or DETAINED results at all**, despite being asked for "a few weak
  ones" — every non-PASS result in the data comes from the deterministic edge cases. Attendance is also skewed
  high (mean 93 %). This is why edge cases are injected deterministically.
- The LLM did not produce arithmetic inconsistencies in these runs (no attended > held, no PASS with < 40
  marks), but the repair layer exists and logs them if they appear.

## 9. Known limitations
- Only one exam session (2026-MAY, REGULAR); no SUPPLEMENTARY rows, so "latest result" logic is only lightly exercised by our data (the validator and loader support multiple sessions).
- Results are from the 2026-MAY semester, when the 75 % rule was in force; the 80 % rule (from 2026-08-01) applies to the current semester. Attendance rows are treated as the current-semester attendance for demo purposes.
- CGPA is LLM/edge-case supplied and is **not** recomputed from the 4 courses (students have earlier semesters not in the data).
- Small (35 students, 7 courses); distributions are not statistically realistic; names may repeat.
- Course `semester` is 4 for all courses regardless of the student's current semester (simplification).
- The document corpus is fictional and much shorter than real regulations.
