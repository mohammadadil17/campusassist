"""Validate student CSVs in the Annex C schema.

Usage:
  .venv/bin/python scripts/validate_students.py --dir data/synthetic_students
  .venv/bin/python scripts/validate_students.py --dir test_students --judge   # S9xxx / JDG* allowed (warn only)

Any subset of students.csv, courses.csv, attendance.csv, results.csv may be present; extra columns are ignored.
Exit code 1 if any ERROR is found. Reusable from Python via `validate_dir()`.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OWN_DIR = ROOT / "data" / "synthetic_students"
FILES = ("students", "courses", "attendance", "results")
REQUIRED_COLUMNS = {
    "students": ["student_id", "full_name", "programme", "batch_year", "current_semester", "cgpa",
                 "active_backlogs"],
    "courses": ["course_code", "course_name", "programme", "semester", "credits"],
    "attendance": ["student_id", "course_code", "classes_held", "classes_attended"],
    "results": ["student_id", "course_code", "exam_session", "exam_type", "internal_marks", "external_marks",
                "total_marks", "max_marks", "result"],
}
SID_RE = re.compile(r"^S\d{4}$")
MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT",
                                      "NOV", "DEC"], 1)}
BACKLOG_RESULTS = {"FAIL", "ABSENT", "DETAINED"}


# ----------------------------- Pydantic v2 row models (schema enforcement) -----------------------------
def _blank_to_none(v):
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None
    if isinstance(v, str):
        try:
            f = float(v)
            return int(f) if f.is_integer() else f
        except ValueError:
            return v
    return v


class StudentRow(BaseModel):
    student_id: str
    full_name: str = Field(min_length=1)
    programme: str = Field(min_length=1)
    batch_year: int = Field(ge=2000, le=2100)
    current_semester: int = Field(ge=1, le=10)
    cgpa: float = Field(ge=0, le=10)
    active_backlogs: int = Field(ge=0)

    @field_validator("student_id")
    @classmethod
    def _sid(cls, v):
        if not SID_RE.match(v):
            raise ValueError("student_id must match S\\d{4}")
        return v


class CourseRow(BaseModel):
    course_code: str = Field(min_length=1)
    course_name: str = Field(min_length=1)
    programme: str = Field(min_length=1)
    semester: int = Field(ge=1, le=10)
    credits: int = Field(ge=0, le=20)


class AttendanceRow(BaseModel):
    student_id: str
    course_code: str
    classes_held: int = Field(gt=0)
    classes_attended: int = Field(ge=0)


class ResultRow(BaseModel):
    student_id: str
    course_code: str
    exam_session: str = Field(min_length=1)
    exam_type: Literal["REGULAR", "SUPPLEMENTARY"]
    internal_marks: Optional[int] = None
    external_marks: Optional[int] = None
    total_marks: Optional[int] = None
    max_marks: int = Field(gt=0)
    result: Literal["PASS", "FAIL", "ABSENT", "DETAINED"]


MODELS = {"students": StudentRow, "courses": CourseRow, "attendance": AttendanceRow, "results": ResultRow}


# ----------------------------------------------- helpers -----------------------------------------------
def pass_mark_pct(default: float = 40.0) -> float:
    """Pass threshold (% of max marks) from rule_registry (PASS-MARK-01); default only if DB not seeded."""
    try:
        from backend.database.db import connection
        with connection() as conn:
            row = conn.execute("SELECT value FROM rule_registry WHERE parameter='min_total_marks_pct' "
                               "ORDER BY effective_from DESC LIMIT 1").fetchone()
        return float(row["value"]) if row else default
    except Exception:
        return default


def session_key(session: str, exam_type: str = "REGULAR") -> tuple:
    m = re.match(r"^(\d{4})-([A-Z]{3})$", session.strip().upper())
    year, mon = (int(m.group(1)), MONTHS.get(m.group(2), 0)) if m else (0, 0)
    return (year, mon, 1 if exam_type == "SUPPLEMENTARY" else 0)


def read_csv_dir(d: Path) -> dict[str, list[dict]]:
    """Read whichever of the 4 CSVs exist. Values stripped; blank -> None; extra columns kept but ignored."""
    out: dict[str, list[dict]] = {}
    for name in FILES:
        p = Path(d) / f"{name}.csv"
        if p.exists():
            with open(p, newline="", encoding="utf-8-sig") as f:
                rd = csv.DictReader(f)
                out[name] = [{(k or "").strip(): _blank_to_none(v.strip() if isinstance(v, str) else v)
                              for k, v in r.items()} for r in rd]
                out[name + "__columns"] = [(c or "").strip() for c in (rd.fieldnames or [])]
    return out


def validate_dir(d: Path | str, judge: bool | None = None, known_students: dict | None = None,
                 known_courses: dict | None = None):
    """Validate a directory. Returns (errors, warnings, parsed) where parsed[name] = list[pydantic rows].

    judge: if True, S9xxx ids and JDG* courses are allowed (warning only). Default: auto (own dir => strict).
    known_students / known_courses: ids already in the DB (for FK checks when a file is absent).
    """
    d = Path(d)
    if judge is None:
        judge = d.resolve() != OWN_DIR.resolve()
    raw = read_csv_dir(d)
    errors: list[str] = []
    warnings: list[str] = []
    parsed: dict[str, list] = {n: [] for n in FILES}
    if not any(n in raw for n in FILES):
        errors.append(f"No Annex C CSV files found in {d}")
        return errors, warnings, parsed

    for name in FILES:
        if name not in raw:
            warnings.append(f"{name}.csv not present (skipped)")
            continue
        cols = raw[name + "__columns"]
        missing = [c for c in REQUIRED_COLUMNS[name] if c not in cols]
        if missing:
            errors.append(f"{name}.csv missing columns: {missing}")
            continue
        extra = [c for c in cols if c not in REQUIRED_COLUMNS[name]]
        if extra:
            warnings.append(f"{name}.csv extra columns ignored: {extra}")
        for i, r in enumerate(raw[name], start=2):
            try:
                row = MODELS[name](**{c: r.get(c) for c in REQUIRED_COLUMNS[name]})
                parsed[name].append(row)
            except ValidationError as e:
                msgs = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
                errors.append(f"{name}.csv line {i}: {msgs}")

    students = {s.student_id: s for s in parsed["students"]}
    courses = {c.course_code: c for c in parsed["courses"]}
    all_students = {**(known_students or {}), **students}
    all_courses = {**(known_courses or {}), **courses}

    # duplicates
    for name, keyf in [("students", lambda r: r.student_id), ("courses", lambda r: r.course_code),
                       ("attendance", lambda r: (r.student_id, r.course_code)),
                       ("results", lambda r: (r.student_id, r.course_code, r.exam_session, r.exam_type))]:
        for k, n in Counter(keyf(r) for r in parsed[name]).items():
            if n > 1:
                errors.append(f"{name}.csv duplicate key {k} ({n} rows)")

    # reserved ids
    def reserved_sid(sid):
        return SID_RE.match(sid) and 9000 <= int(sid[1:]) <= 9999

    for s in parsed["students"]:
        if reserved_sid(s.student_id):
            (warnings if judge else errors).append(f"student {s.student_id} is in reserved judge range S9000-S9999")
    for c in parsed["courses"]:
        if c.course_code.upper().startswith("JDG"):
            (warnings if judge else errors).append(f"course {c.course_code} uses reserved JDG prefix")

    def check_fk(name, r):
        ok = True
        if not SID_RE.match(r.student_id):
            errors.append(f"{name}: bad student_id format {r.student_id}")
            ok = False
        if all_students and r.student_id not in all_students:
            errors.append(f"{name}: student {r.student_id} not found in students (FK)")
            ok = False
        if all_courses and r.course_code not in all_courses:
            errors.append(f"{name}: course {r.course_code} not found in courses (FK)")
            ok = False
        if ok and r.student_id in all_students and r.course_code in all_courses:
            sp = getattr(all_students[r.student_id], "programme", None)
            cp = getattr(all_courses[r.course_code], "programme", None)
            if sp and cp and cp.upper() != "ALL" and sp not in [x.strip() for x in cp.split(",")]:
                warnings.append(f"{name}: {r.student_id} ({sp}) has course {r.course_code} of programme {cp}")
        return ok

    for a in parsed["attendance"]:
        check_fk("attendance", a)
        if a.classes_attended > a.classes_held:
            errors.append(f"attendance: {a.student_id}/{a.course_code} attended {a.classes_attended} > held "
                          f"{a.classes_held}")

    pm = pass_mark_pct()
    latest: dict[tuple, ResultRow] = {}
    for r in parsed["results"]:
        check_fk("results", r)
        tag = f"results: {r.student_id}/{r.course_code}/{r.exam_session}/{r.exam_type}"
        if r.max_marks == 100:
            if r.internal_marks is not None and not 0 <= r.internal_marks <= 40:
                errors.append(f"{tag} internal_marks {r.internal_marks} outside 0-40")
            if r.external_marks is not None and not 0 <= r.external_marks <= 60:
                errors.append(f"{tag} external_marks {r.external_marks} outside 0-60")
        for f in ("internal_marks", "external_marks", "total_marks"):
            v = getattr(r, f)
            if v is not None and (v < 0 or v > r.max_marks):
                errors.append(f"{tag} {f} {v} outside 0-{r.max_marks}")
        if r.internal_marks is not None and r.external_marks is not None and r.total_marks is not None \
                and r.total_marks != r.internal_marks + r.external_marks:
            errors.append(f"{tag} total {r.total_marks} != internal {r.internal_marks} + external "
                          f"{r.external_marks}")
        if r.result in ("PASS", "FAIL"):
            if r.total_marks is None:
                errors.append(f"{tag} result {r.result} requires total_marks")
            else:
                passed = r.total_marks >= pm / 100.0 * r.max_marks
                if passed != (r.result == "PASS"):
                    errors.append(f"{tag} result {r.result} inconsistent with total {r.total_marks}/"
                                  f"{r.max_marks} (pass mark {pm}%)")
        key = (r.student_id, r.course_code)
        if key not in latest or session_key(r.exam_session, r.exam_type) > \
                session_key(latest[key].exam_session, latest[key].exam_type):
            latest[key] = r

    # active_backlogs consistency (warning: DB may hold older results not in this dir)
    if parsed["results"]:
        backlogs = defaultdict(int)
        for (sid, _), r in latest.items():
            if r.result in BACKLOG_RESULTS:
                backlogs[sid] += 1
        for s in parsed["students"]:
            if s.active_backlogs != backlogs.get(s.student_id, 0):
                warnings.append(f"students: {s.student_id} active_backlogs={s.active_backlogs} but latest results "
                                f"show {backlogs.get(s.student_id, 0)}")
    return errors, warnings, parsed


def format_report(d, errors, warnings, parsed) -> str:
    lines = [f"Validation report for {d}",
             "Row counts: " + ", ".join(f"{n}={len(parsed[n])}" for n in FILES),
             f"ERRORS: {len(errors)}"] + [f"  ERROR {e}" for e in errors] + \
            [f"WARNINGS: {len(warnings)}"] + [f"  WARN  {w}" for w in warnings] + \
            ["RESULT: " + ("FAIL" if errors else "PASS")]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(OWN_DIR))
    ap.add_argument("--judge", action="store_true", help="allow S9xxx / JDG* (warn only)")
    ap.add_argument("--report", help="also write the report to this file")
    a = ap.parse_args()
    errors, warnings, parsed = validate_dir(a.dir, judge=True if a.judge else None)
    rep = format_report(a.dir, errors, warnings, parsed)
    print(rep)
    report_path = a.report or (Path(a.dir) / "validation_report.txt"
                               if Path(a.dir).resolve() == OWN_DIR.resolve() else None)
    if report_path:
        Path(report_path).write_text(rep + "\n", encoding="utf-8")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
