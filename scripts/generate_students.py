"""Generate synthetic student data (Annex C schema) with a local LLM (Ollama), then enforce edge cases.

Pipeline:
 1. Fixed course catalogue (deterministic).
 2. LLM (Ollama /api/chat, `format` = JSON schema, temperature 0.4) generates batches of students with
    per-course attendance and marks. Each response is parsed with Pydantic v2; invalid JSON / schema
    violations are retried (max 3 attempts per batch).
 3. Deterministic repair of LLM output (attended<=held, total=internal+external, result consistent with
    marks) -- every repair is logged as an "LLM error" in generation_log.json.
 4. Fixed edge-case students S1001-S1010 are injected/overwritten DETERMINISTICALLY (LLM not trusted).
 5. active_backlogs recomputed from results.

Usage:
  .venv/bin/python scripts/generate_students.py            # LLM
  .venv/bin/python scripts/generate_students.py --offline  # seeded random fallback (no LLM)
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

import requests
from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.core.config import LLM_MODEL, OLLAMA_URL  # noqa: E402

OUT_DIR = ROOT / "data" / "synthetic_students"
SESSION = "2026-MAY"
TEMPERATURE = 0.4
MAX_RETRIES = 3
N_STUDENTS = 35          # S1001..S1035
BATCH_SIZE = 5
SEED = 42

COURSES = [
    # course_code, course_name, programme, semester, credits
    ("CS201", "Data Structures", "B.Tech CSE", 4, 4),
    ("CS202", "Database Systems", "B.Tech CSE", 4, 4),
    ("MA201", "Mathematics III", "B.Tech CSE", 4, 4),
    ("HS201", "Professional Communication", "B.Tech CSE", 4, 2),
    ("EC201", "Signals and Systems", "B.Tech ECE", 4, 4),
    ("EC202", "Digital Electronics", "B.Tech ECE", 4, 4),
    ("MA202", "Probability and Statistics", "B.Tech ECE", 4, 4),
]
PROGRAMMES = ["B.Tech CSE", "B.Tech ECE"]
BATCH_SEM = {2023: 7, 2024: 5}   # current semester as of Dec 2026 (odd semester)


def courses_of(prog: str) -> list[str]:
    return [c[0] for c in COURSES if c[2] == prog]


# ------------------------------------ LLM output schema (Pydantic v2) ------------------------------------
class LLMCourseRecord(BaseModel):
    course_code: str
    classes_held: int = Field(gt=0, le=100)
    classes_attended: int = Field(ge=0, le=100)
    internal_marks: Optional[int] = Field(default=None, ge=0, le=40)
    external_marks: Optional[int] = Field(default=None, ge=0, le=60)
    result: Literal["PASS", "FAIL", "ABSENT", "DETAINED"]


class LLMStudent(BaseModel):
    student_id: str = Field(pattern=r"^S\d{4}$")
    full_name: str = Field(min_length=3)
    programme: Literal["B.Tech CSE", "B.Tech ECE"]
    batch_year: Literal[2023, 2024]
    cgpa: float = Field(ge=0, le=10)
    records: list[LLMCourseRecord]


class LLMBatch(BaseModel):
    students: list[LLMStudent]


SYSTEM_PROMPT = (
    "You generate realistic but entirely FICTIONAL synthetic student records for a fictional Indian "
    "engineering college (Northbridge Institute of Technology). Never use real people's names; invent "
    "plausible Indian-style names. Output only JSON that matches the provided schema."
)

USER_PROMPT_TEMPLATE = """Generate exactly {n} synthetic students with these student IDs: {ids}.
Programme assignment (use exactly): {assign}.
Rules:
- batch_year is 2023 or 2024 (mix them).
- cgpa between 5.0 and 9.8 with two decimals; most students between 6.5 and 8.8.
- "records" must contain exactly one entry for EACH course of the student's programme:
  B.Tech CSE courses: CS201 Data Structures, CS202 Database Systems, MA201 Mathematics III, HS201 Professional Communication.
  B.Tech ECE courses: EC201 Signals and Systems, EC202 Digital Electronics, MA202 Probability and Statistics.
- classes_held between 40 and 60; classes_attended <= classes_held; most students attend 75-98% of classes.
- internal_marks 0-40, external_marks 0-60 (total out of 100).
- result is PASS if internal_marks + external_marks >= 40, otherwise FAIL. Rarely (at most 1 in this batch) use ABSENT (external_marks null) or DETAINED (attendance below 75%, both marks null).
- Vary the data realistically: some strong students, some average, a few weak ones.
- Every record of a PASS or FAIL result MUST include integer internal_marks and external_marks.
- Every full_name must be unique and different from these already-used names: {avoid}.
"""


def llm_json_schema() -> dict:
    return LLMBatch.model_json_schema()


def call_llm(user_prompt: str, log: dict) -> LLMBatch:
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        t0 = time.time()
        log["llm_calls"] += 1
        try:
            resp = requests.post(f"{OLLAMA_URL}/api/chat", timeout=600, json={
                "model": LLM_MODEL, "stream": False, "format": llm_json_schema(),
                "options": {"temperature": TEMPERATURE, "num_ctx": 8192, "num_predict": 4096},
                "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                             {"role": "user", "content": user_prompt}]})
            resp.raise_for_status()
            content = resp.json()["message"]["content"]
            batch = LLMBatch.model_validate_json(content)
            log["calls"].append({"attempt": attempt, "ok": True, "seconds": round(time.time() - t0, 1)})
            return batch
        except (requests.RequestException, KeyError, ValidationError, ValueError) as e:
            last_err = e
            msg = str(e).splitlines()[0][:300]
            log["calls"].append({"attempt": attempt, "ok": False, "error": msg,
                                 "seconds": round(time.time() - t0, 1)})
            log["llm_errors"].append(f"invalid/failed response (attempt {attempt}): {msg}")
            print(f"  LLM attempt {attempt} failed: {msg}")
    raise RuntimeError(f"LLM failed after {MAX_RETRIES} attempts: {last_err}")


def assign_programmes(ids: list[str], rng: random.Random) -> dict[str, str]:
    return {sid: PROGRAMMES[i % 2] for i, sid in enumerate(ids)}


# ----------------------------------------- generation backends -----------------------------------------
def generate_llm(ids: list[str], log: dict, prompts: list[str]) -> list[dict]:
    rng = random.Random(SEED)
    progs = assign_programmes(ids, rng)
    out = []
    for i in range(0, len(ids), BATCH_SIZE):
        chunk = ids[i:i + BATCH_SIZE]
        assign = ", ".join(f"{s}={progs[s]}" for s in chunk)
        used = sorted({s['full_name'] for s in out})
        prompt = USER_PROMPT_TEMPLATE.format(n=len(chunk), ids=", ".join(chunk), assign=assign,
                                             avoid=", ".join(used) or "(none yet)")
        prompts.append(prompt)
        print(f"LLM batch {chunk[0]}..{chunk[-1]}")
        batch = call_llm(prompt, log)
        got = {s.student_id: s for s in batch.students}
        for sid in chunk:
            if sid not in got:
                log["llm_errors"].append(f"{sid}: missing from LLM batch -> filled by seeded generator")
                out.append(offline_student(sid, progs[sid], rng))
                continue
            s = got[sid]
            if s.programme != progs[sid]:
                log["llm_errors"].append(f"{sid}: programme {s.programme} != requested {progs[sid]} -> fixed")
            if s.full_name in {o['full_name'] for o in out}:
                log["llm_errors"].append(f"{sid}: duplicate name '{s.full_name}' despite instruction (kept)")
            out.append(repair(s.model_dump(), progs[sid], log))
        extra = set(got) - set(chunk)
        if extra:
            log["llm_errors"].append(f"LLM returned unrequested ids {sorted(extra)} -> dropped")
    return out


def offline_student(sid: str, prog: str, rng: random.Random) -> dict:
    first = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Ananya", "Vihaan", "Isha", "Arjun", "Sneha",
             "Nikhil", "Pooja", "Siddharth", "Kavya", "Rahul", "Tanvi", "Aditya", "Riya", "Varun", "Neha"]
    last = ["Sharma", "Iyer", "Reddy", "Nair", "Patel", "Gupta", "Menon", "Rao", "Joshi", "Kulkarni",
            "Banerjee", "Verma", "Pillai", "Desai", "Chatterjee"]
    cgpa = round(min(9.8, max(5.0, rng.gauss(7.6, 0.9))), 2)
    recs = []
    for c in courses_of(prog):
        held = rng.randint(40, 60)
        att = min(held, int(held * rng.uniform(0.76, 0.98)))
        internal = rng.randint(18, 38)
        external = rng.randint(20, 56)
        recs.append(dict(course_code=c, classes_held=held, classes_attended=att, internal_marks=internal,
                         external_marks=external, result="PASS" if internal + external >= 40 else "FAIL"))
    return dict(student_id=sid, full_name=f"{rng.choice(first)} {rng.choice(last)}", programme=prog,
                batch_year=rng.choice([2023, 2024]), cgpa=cgpa, records=recs)


def generate_offline(ids: list[str]) -> list[dict]:
    rng = random.Random(SEED)
    progs = assign_programmes(ids, rng)
    return [offline_student(sid, progs[sid], rng) for sid in ids]


def repair(s: dict, prog: str, log: dict) -> dict:
    """Deterministically fix LLM inconsistencies; log each fix."""
    sid = s["student_id"]
    rng = random.Random(f"{SEED}-{sid}")  # deterministic per-student fill values
    s["programme"] = prog
    want = courses_of(prog)
    recs = {}
    for r in s["records"]:
        if r["course_code"] not in want:
            log["llm_errors"].append(f"{sid}: course {r['course_code']} not in {prog} -> dropped")
            continue
        if r["course_code"] in recs:
            log["llm_errors"].append(f"{sid}: duplicate record for {r['course_code']} -> dropped")
            continue
        if r["classes_attended"] > r["classes_held"]:
            log["llm_errors"].append(f"{sid}/{r['course_code']}: attended {r['classes_attended']} > held "
                                     f"{r['classes_held']} -> clamped")
            r["classes_attended"] = r["classes_held"]
        res = r["result"]
        if res in ("PASS", "FAIL"):
            if r["internal_marks"] is None or r["external_marks"] is None:
                log["llm_errors"].append(f"{sid}/{r['course_code']}: {res} with missing marks -> filled")
                if r["internal_marks"] is None:
                    r["internal_marks"] = rng.randint(18, 38) if res == "PASS" else rng.randint(5, 15)
                if r["external_marks"] is None:
                    r["external_marks"] = rng.randint(24, 55) if res == "PASS" else rng.randint(5, 20)
            correct = "PASS" if r["internal_marks"] + r["external_marks"] >= 40 else "FAIL"
            if correct != res:
                log["llm_errors"].append(f"{sid}/{r['course_code']}: result {res} but total "
                                         f"{r['internal_marks'] + r['external_marks']} -> set {correct}")
                r["result"] = correct
        elif res == "ABSENT":
            if r["external_marks"] is not None:
                log["llm_errors"].append(f"{sid}/{r['course_code']}: ABSENT with external marks -> nulled")
            r["external_marks"] = None
        elif res == "DETAINED":
            if r["internal_marks"] is not None or r["external_marks"] is not None:
                log["llm_errors"].append(f"{sid}/{r['course_code']}: DETAINED with marks -> nulled")
            r["internal_marks"] = r["external_marks"] = None
        recs[r["course_code"]] = r
    for c in want:
        if c not in recs:
            log["llm_errors"].append(f"{sid}: missing record for {c} -> filled by seeded generator")
            held = rng.randint(40, 60)
            recs[c] = dict(course_code=c, classes_held=held, classes_attended=int(held * rng.uniform(0.78, 0.97)),
                           internal_marks=rng.randint(20, 36), external_marks=rng.randint(26, 52), result="PASS")
    s["records"] = [recs[c] for c in want]
    s["cgpa"] = round(float(s["cgpa"]), 2)
    return s


# ------------------------------------- deterministic edge cases -------------------------------------
def rec(c, held=50, att=45, internal=30, external=40, result="PASS"):
    return dict(course_code=c, classes_held=held, classes_attended=att, internal_marks=internal,
                external_marks=external, result=result)


def edge_cases() -> dict[str, dict]:
    """S1001-S1010 exactly as specified in docs/CONTRACTS.md. Names come from the generator."""
    cse, ece = "B.Tech CSE", "B.Tech ECE"

    def build(prog, batch, cgpa, overrides=None):
        overrides = overrides or {}
        return dict(programme=prog, batch_year=batch, cgpa=cgpa,
                    records=[overrides.get(c, rec(c)) for c in courses_of(prog)])

    return {
        "S1001": build(cse, 2023, 7.85, {"CS201": rec("CS201", 50, 40, 32, 45)}),
        "S1002": build(cse, 2023, 8.10, {"CS201": rec("CS201", 50, 39, 30, 44),
                                         "CS202": rec("CS202", 40, 30, 29, 41)}),
        "S1003": build(cse, 2023, 7.20, {"CS201": rec("CS201", 50, 44, 15, 24, "FAIL")}),
        "S1004": build(cse, 2024, 7.50, {"MA201": rec("MA201", 50, 42, 28, None, "ABSENT")}),
        "S1005": build(cse, 2024, 7.40, {"CS202": rec("CS202", 50, 30, None, None, "DETAINED")}),
        "S1006": build(cse, 2023, 5.90, {"CS201": rec("CS201", 50, 41, 14, 18, "FAIL"),
                                         "CS202": rec("CS202", 50, 40, 12, 20, "FAIL"),
                                         "MA201": rec("MA201", 50, 43, 16, 17, "FAIL")}),
        "S1007": build(cse, 2023, 7.00),
        "S1008": build(cse, 2023, 6.99),
        "S1009": build(ece, 2023, 8.20),
        "S1010": build(ece, 2024, 6.80, {"EC201": rec("EC201", 50, 43, 18, 12, "FAIL")}),
    }


# ------------------------------------------------ output ------------------------------------------------
def to_tables(students: list[dict]):
    srows, arows, rrows = [], [], []
    for s in students:
        backlogs = 0
        for r in s["records"]:
            arows.append(dict(student_id=s["student_id"], course_code=r["course_code"],
                              classes_held=r["classes_held"], classes_attended=r["classes_attended"]))
            i, e = r["internal_marks"], r["external_marks"]
            total = i + e if (i is not None and e is not None) else None
            rrows.append(dict(student_id=s["student_id"], course_code=r["course_code"], exam_session=SESSION,
                              exam_type="REGULAR", internal_marks=i, external_marks=e, total_marks=total,
                              max_marks=100, result=r["result"]))
            backlogs += r["result"] in ("FAIL", "ABSENT", "DETAINED")
        srows.append(dict(student_id=s["student_id"], full_name=s["full_name"], programme=s["programme"],
                          batch_year=s["batch_year"], current_semester=BATCH_SEM[s["batch_year"]],
                          cgpa=f"{s['cgpa']:.2f}", active_backlogs=backlogs))
    crows = [dict(course_code=c, course_name=n, programme=p, semester=sem, credits=cr)
             for c, n, p, sem, cr in COURSES]
    return srows, crows, arows, rrows


def write_csv(path: Path, rows: list[dict]):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if v is None else v) for k, v in r.items()})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="seeded random generator instead of the LLM")
    ap.add_argument("--n", type=int, default=N_STUDENTS)
    a = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ids = [f"S{1001 + i}" for i in range(a.n)]
    log = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "mode": "offline" if a.offline else "llm", "model": None if a.offline else LLM_MODEL,
           "ollama_url": None if a.offline else OLLAMA_URL, "temperature": None if a.offline else TEMPERATURE,
           "max_retries": MAX_RETRIES, "batch_size": BATCH_SIZE, "seed": SEED, "llm_calls": 0, "calls": [],
           "llm_errors": [], "edge_case_overrides": []}
    prompts: list[str] = []
    if a.offline:
        students = generate_offline(ids)
    else:
        try:
            students = generate_llm(ids, log, prompts)
        except RuntimeError as e:
            print(f"LLM generation failed ({e}); falling back to --offline")
            log["mode"] = "offline-fallback"
            log["llm_errors"].append(f"FATAL: {e}")
            students = generate_offline(ids)

    # Deterministic edge-case injection (keep generated name, overwrite everything else).
    by_id = {s["student_id"]: s for s in students}
    for sid, spec in edge_cases().items():
        base = by_id.get(sid) or {"student_id": sid, "full_name": f"Student {sid}"}
        before = {k: base.get(k) for k in ("programme", "batch_year", "cgpa")}
        base.update(spec)
        by_id[sid] = base
        log["edge_case_overrides"].append({"student_id": sid, "llm_values_before": before,
                                           "forced": {k: spec[k] for k in ("programme", "batch_year", "cgpa")}})
    students = [by_id[s] for s in sorted(by_id)]

    srows, crows, arows, rrows = to_tables(students)
    for name, rows in [("students", srows), ("courses", crows), ("attendance", arows), ("results", rrows)]:
        write_csv(OUT_DIR / f"{name}.csv", rows)
    log["row_counts"] = {"students": len(srows), "courses": len(crows), "attendance": len(arows),
                         "results": len(rrows)}
    (OUT_DIR / "generation_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")

    md = ["# Verbatim LLM prompts used by scripts/generate_students.py", "",
          f"Model: `{LLM_MODEL}` via Ollama `/api/chat`, temperature {TEMPERATURE}, `format` = JSON schema "
          f"of `LLMBatch` (below), max {MAX_RETRIES} attempts per batch. Mode of last run: **{log['mode']}**.",
          "", "## System prompt", "", "```", SYSTEM_PROMPT, "```", "", "## User prompt template", "", "```",
          USER_PROMPT_TEMPLATE, "```", "", "## JSON schema passed as `format`", "", "```json",
          json.dumps(llm_json_schema(), indent=2), "```", ""]
    for i, p in enumerate(prompts, 1):
        md += [f"## User prompt sent, batch {i}", "", "```", p, "```", ""]
    (OUT_DIR / "prompts.md").write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {log['row_counts']} to {OUT_DIR}; mode={log['mode']}; llm_calls={log['llm_calls']}; "
          f"llm_errors={len(log['llm_errors'])}")


if __name__ == "__main__":
    main()
