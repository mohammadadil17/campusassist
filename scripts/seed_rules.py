"""Seed the rule_registry table (idempotent upsert).

All eligibility thresholds used by backend/tools come from this table, never from constants.
Usage: .venv/bin/python scripts/seed_rules.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.database.db import connection, init_db  # noqa: E402

# (rule_id, description, parameter, operator, value, effective_from, effective_to, source_doc_id, section)
RULES = [
    ("ATT-MIN-01", "Minimum per-course attendance (%) required to appear in the end-semester examination "
     "(original regulation; superseded by ACAD-2026-08 from 2026-08-01).",
     "min_attendance_pct", ">=", "75", "2024-07-01", None, "ACAD-REG-2024", "7.2"),
    ("ATT-MIN-02", "Revised minimum per-course attendance (%) required to appear in the end-semester "
     "examination, effective 2026-08-01.",
     "min_attendance_pct", ">=", "80", "2026-08-01", None, "ACAD-2026-08", "1"),
    ("ATT-CONDONE-01", "Maximum attendance shortfall (percentage points) that the Dean (Academics) may condone "
     "on medical grounds.",
     "max_condonation_pct", "<=", "10", "2024-07-01", None, "ACAD-REG-2024", "7.3"),
    ("PASS-MARK-01", "Minimum total marks (% of maximum marks, internal + external) required to pass a course.",
     "min_total_marks_pct", ">=", "40", "2024-07-01", None, "ACAD-REG-2024", "8.1"),
    ("SUPP-ELIG-01", "Regular-exam results that make a student eligible for the supplementary examination "
     "(DETAINED students are not eligible).",
     "supplementary_eligible_results", "in", "FAIL,ABSENT", "2024-07-01", None, "ACAD-REG-2024", "9.1"),
    ("PLC-CGPA-01", "Minimum CGPA (10-point scale) required to register for campus placement.",
     "min_cgpa_placement", ">=", "7.0", "2025-06-01", None, "PLACE-POL-2025", "3.1"),
    ("PLC-BACKLOG-01", "Maximum number of active backlogs allowed at the time of placement registration.",
     "max_active_backlogs_placement", "<=", "0", "2025-06-01", None, "PLACE-POL-2025", "3.2"),
    ("FEE-SUPP-01", "Supplementary examination fee in INR per course.",
     "supplementary_fee_per_course", "=", "500", "2026-07-01", None, "FEE-NOTICE-2026", "2"),
    ("FEE-SUPP-02", "Revised supplementary examination fee in INR per course, effective 2027-01-15.",
     "supplementary_fee_per_course", "=", "750", "2027-01-15", None, "EXAM-CIRC-2027-01", "1"),
]

SQL = """INSERT INTO rule_registry (rule_id, description, parameter, operator, value, scope_programmes,
 scope_batches, effective_from, effective_to, source_doc_id, source_section)
 VALUES (?,?,?,?,?,'ALL','ALL',?,?,?,?)
 ON CONFLICT(rule_id) DO UPDATE SET description=excluded.description, parameter=excluded.parameter,
 operator=excluded.operator, value=excluded.value, scope_programmes=excluded.scope_programmes,
 scope_batches=excluded.scope_batches, effective_from=excluded.effective_from,
 effective_to=excluded.effective_to, source_doc_id=excluded.source_doc_id,
 source_section=excluded.source_section"""


def seed_rules() -> int:
    init_db()
    with connection() as conn:
        conn.executemany(SQL, RULES)
        return conn.execute("SELECT COUNT(*) FROM rule_registry").fetchone()[0]


if __name__ == "__main__":
    n = seed_rules()
    print(f"rule_registry seeded: {len(RULES)} rules upserted, {n} rows total")
