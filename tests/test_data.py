"""Tests for the synthetic-data validator and loader (scripts/validate_students.py, scripts/load_students.py)."""
import csv
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import backend.database.db as db  # noqa: E402
import load_students  # noqa: E402
import validate_students  # noqa: E402


def _write(d: Path, name: str, rows: list[dict]):
    with open(d / f"{name}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    return tmp_path / "test.db"


def _good_dir(d: Path, sid="S9001", course="JDG101") -> Path:
    d.mkdir(parents=True, exist_ok=True)
    _write(d, "students", [dict(student_id=sid, full_name="Test Student", programme="B.Tech CSE", batch_year=2023,
                                current_semester=7, cgpa=7.5, active_backlogs=1, extra_col="ignored")])
    _write(d, "courses", [dict(course_code=course, course_name="Judge Course", programme="B.Tech CSE", semester=4,
                               credits=4)])
    _write(d, "attendance", [dict(student_id=sid, course_code=course, classes_held=50, classes_attended=40)])
    _write(d, "results", [dict(student_id=sid, course_code=course, exam_session="2026-MAY", exam_type="REGULAR",
                               internal_marks=15, external_marks=24, total_marks=39, max_marks=100,
                               result="FAIL")])
    return d


def test_valid_judge_dir_passes(tmp_path, tmp_db):
    errors, warnings, parsed = validate_students.validate_dir(_good_dir(tmp_path / "j"), judge=True)
    assert errors == []
    assert any("S9000-S9999" in w for w in warnings)
    assert len(parsed["results"]) == 1


def test_reserved_ids_are_errors_in_own_data(tmp_path, tmp_db):
    errors, _, _ = validate_students.validate_dir(_good_dir(tmp_path / "o"), judge=False)
    assert any("S9000-S9999" in e for e in errors)
    assert any("JDG" in e for e in errors)


def test_attended_gt_held_caught(tmp_path, tmp_db):
    d = _good_dir(tmp_path / "a", sid="S1001", course="CS201")
    _write(d, "attendance", [dict(student_id="S1001", course_code="CS201", classes_held=40, classes_attended=45)])
    errors, _, _ = validate_students.validate_dir(d)
    assert any("attended 45 > held 40" in e for e in errors)


def test_total_mismatch_and_inconsistent_result_caught(tmp_path, tmp_db):
    d = _good_dir(tmp_path / "t", sid="S1001", course="CS201")
    _write(d, "results", [dict(student_id="S1001", course_code="CS201", exam_session="2026-MAY",
                               exam_type="REGULAR", internal_marks=15, external_marks=24, total_marks=45,
                               max_marks=100, result="FAIL")])
    errors, _, _ = validate_students.validate_dir(d)
    assert any("!= internal" in e for e in errors)
    assert any("inconsistent with total" in e for e in errors)


def test_fk_violation_caught(tmp_path, tmp_db):
    d = _good_dir(tmp_path / "f", sid="S1001", course="CS201")
    _write(d, "attendance", [dict(student_id="S1999", course_code="CS201", classes_held=40, classes_attended=30)])
    errors, _, _ = validate_students.validate_dir(d)
    assert any("S1999 not found" in e for e in errors)


def test_absent_and_detained_allow_blank_marks(tmp_path, tmp_db):
    d = _good_dir(tmp_path / "b", sid="S1001", course="CS201")
    _write(d, "students", [dict(student_id="S1001", full_name="X Y", programme="B.Tech CSE", batch_year=2023,
                                current_semester=7, cgpa=7.0, active_backlogs=1)])
    _write(d, "results", [dict(student_id="S1001", course_code="CS201", exam_session="2026-MAY",
                               exam_type="REGULAR", internal_marks="", external_marks="", total_marks="",
                               max_marks=100, result="DETAINED")])
    errors, warnings, _ = validate_students.validate_dir(d)
    assert errors == []


def test_loader_loads_judge_dir_into_temp_db(tmp_path, tmp_db):
    res = load_students.load_dir(_good_dir(tmp_path / "judge"), judge=True)
    assert res["errors"] == []
    assert res["loaded"] == {"students": 1, "courses": 1, "attendance": 1, "results": 1}
    con = sqlite3.connect(tmp_db)
    assert con.execute("SELECT cgpa, active_backlogs FROM students WHERE student_id='S9001'").fetchone() == (7.5, 1)
    assert con.execute("SELECT total_marks, result FROM results").fetchone() == (39, "FAIL")
    # idempotent upsert + subset of files (attendance only) with FK resolved against DB
    sub = tmp_path / "sub"
    sub.mkdir()
    _write(sub, "attendance", [dict(student_id="S9001", course_code="JDG101", classes_held=50, classes_attended=45)])
    res2 = load_students.load_dir(sub, judge=True)
    assert res2["errors"] == [] and res2["loaded"] == {"attendance": 1}
    assert con.execute("SELECT classes_attended FROM attendance").fetchone() == (45,)


def test_loader_rejects_invalid(tmp_path, tmp_db):
    d = _good_dir(tmp_path / "bad", sid="S1001", course="CS201")
    _write(d, "attendance", [dict(student_id="S1001", course_code="CS201", classes_held=40, classes_attended=45)])
    res = load_students.load_dir(d)
    assert res["errors"] and res["loaded"] == {}
