"""Validate and load Annex C student CSVs into SQLite (upsert).

Usage:
  .venv/bin/python scripts/load_students.py --dir data/synthetic_students
  .venv/bin/python scripts/load_students.py --dir test_students            # judge data (S9xxx, JDG*) OK
  .venv/bin/python scripts/load_students.py --dir data/synthetic_students --replace   # wipe 4 tables first

Any subset of students.csv / courses.csv / attendance.csv / results.csv may be present; extra columns are
ignored. Foreign keys are checked against both the files and the rows already in the database.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validate_students import (CourseRow, StudentRow, format_report,  # noqa: E402
                               validate_dir)

from backend.database import db  # noqa: E402

UPSERT = {
    "students": ("student_id", ["student_id", "full_name", "programme", "batch_year", "current_semester",
                                "cgpa", "active_backlogs"]),
    "courses": ("course_code", ["course_code", "course_name", "programme", "semester", "credits"]),
    "attendance": ("student_id, course_code", ["student_id", "course_code", "classes_held",
                                               "classes_attended"]),
    "results": ("student_id, course_code, exam_session, exam_type",
                ["student_id", "course_code", "exam_session", "exam_type", "internal_marks", "external_marks",
                 "total_marks", "max_marks", "result"]),
}


def _existing(conn):
    st = {r["student_id"]: StudentRow(**dict(r)) for r in conn.execute("SELECT * FROM students")}
    co = {r["course_code"]: CourseRow(**dict(r)) for r in conn.execute("SELECT * FROM courses")}
    return st, co


def load_dir(d: str | Path, replace: bool = False, force: bool = False, judge: bool | None = None) -> dict:
    """Validate then upsert. Returns {"loaded": {table: n}, "errors": [...], "warnings": [...]}."""
    db.init_db()
    with db.connection() as conn:
        known_s, known_c = ({}, {}) if replace else _existing(conn)
    errors, warnings, parsed = validate_dir(d, judge=judge, known_students=known_s, known_courses=known_c)
    print(format_report(d, errors, warnings, parsed))
    if errors and not force:
        return {"loaded": {}, "errors": errors, "warnings": warnings}
    loaded = {}
    with db.connection() as conn:
        if replace:
            for t in ("results", "attendance", "students", "courses"):
                conn.execute(f"DELETE FROM {t}")
        for table in ("students", "courses", "attendance", "results"):
            rows = parsed.get(table) or []
            if not rows:
                continue
            key, cols = UPSERT[table]
            keycols = [k.strip() for k in key.split(",")]
            sets = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in keycols)
            sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
                   f"ON CONFLICT({key}) DO UPDATE SET {sets}")
            conn.executemany(sql, [tuple(getattr(r, c) for c in cols) for r in rows])
            loaded[table] = len(rows)
    print(f"Loaded into {db.DB_PATH}: {loaded}")
    return {"loaded": loaded, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--replace", action="store_true", help="delete all student/course/attendance/result rows first")
    ap.add_argument("--force", action="store_true", help="load valid rows even if validation errors exist")
    ap.add_argument("--judge", action="store_true", help="allow S9xxx / JDG* ids (warn only)")
    a = ap.parse_args()
    res = load_dir(a.dir, replace=a.replace, force=a.force, judge=True if a.judge else None)
    if res["errors"] and not a.force:
        print("Aborted: validation errors (use --force to load anyway)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
