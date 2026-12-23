"""Deterministic tools over SQLite + rule registry.

Every function takes the student_id that came from the X-Student-Id header (never from text).
Outputs are plain dicts so they can be shown in the response and the audit record.
Personal names are deliberately NOT returned to keep tool outputs and audit logs minimal (R7).
"""
from __future__ import annotations

import re

from backend.database.db import connection
from backend.tools import rules as R

ROMAN = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii"}
STOP = {"and", "of", "the", "for", "in", "to", "with", "systems", "system"}
ALIASES = {"maths": "mathematics", "math": "mathematics", "dbms": "database", "ds": "data structures",
           "dsa": "data structures", "stats": "statistics", "comm": "communication"}


# ---------------------------------------------------------------- lookups
def get_student_profile(student_id: str) -> dict | None:
    with connection() as conn:
        row = conn.execute("SELECT student_id, programme, batch_year, current_semester, cgpa, active_backlogs "
                           "FROM students WHERE student_id = ?", (student_id,)).fetchone()
    return dict(row) if row else None


def student_courses(student_id: str) -> list[dict]:
    with connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT c.course_code, c.course_name FROM courses c WHERE c.course_code IN ("
            " SELECT course_code FROM attendance WHERE student_id = ? UNION"
            " SELECT course_code FROM results WHERE student_id = ?) ORDER BY c.course_code",
            (student_id, student_id)).fetchall()
    return [dict(r) for r in rows]


def match_courses(text: str, courses: list[dict]) -> list[dict]:
    """Deterministic course resolution from free text (code or distinctive name words)."""
    q = text.lower()
    for k, v in ALIASES.items():
        q = re.sub(rf"\b{k}\b", v, q)
    hits = []
    for c in courses:
        if re.search(rf"\b{c['course_code'].lower()}\b", q):
            hits.append(c)
            continue
        words = [w for w in re.findall(r"[a-z]+", c["course_name"].lower()) if w not in ROMAN and w not in STOP]
        if words and all(re.search(rf"\b{w}", q) for w in words):
            hits.append(c)
    return hits


# ---------------------------------------------------------------- tools
def get_attendance(student_id: str, course_code: str) -> dict:
    with connection() as conn:
        row = conn.execute("SELECT classes_held, classes_attended FROM attendance WHERE student_id=? AND course_code=?",
                           (student_id, course_code)).fetchone()
    if not row:
        return {"course_code": course_code, "error": "no attendance record"}
    held, att = row["classes_held"], row["classes_attended"]
    return {"course_code": course_code, "classes_held": held, "classes_attended": att,
            "attendance_pct": round(att * 100.0 / held, 2)}


def get_latest_result(student_id: str, course_code: str) -> dict:
    with connection() as conn:
        row = conn.execute(
            "SELECT course_code, exam_session, exam_type, internal_marks, external_marks, total_marks, max_marks, result "
            "FROM results WHERE student_id=? AND course_code=? "
            "ORDER BY exam_session DESC, CASE exam_type WHEN 'SUPPLEMENTARY' THEN 1 ELSE 0 END DESC LIMIT 1",
            (student_id, course_code)).fetchone()
    return dict(row) if row else {"course_code": course_code, "error": "no result record"}


def check_exam_eligibility(student_id: str, course_code: str, as_of: str, profile: dict) -> dict:
    att = get_attendance(student_id, course_code)
    rule = R.get_rule("min_attendance_pct", as_of, profile["programme"], profile["batch_year"])
    if "error" in att:
        return {"course_code": course_code, "result": "UNKNOWN", "reason": att["error"]}
    if rule["status"] != "ok":
        return {"course_code": course_code, "result": "UNDETERMINED", "reason": rule["decision"], "rule_status": rule["status"]}
    r = rule["rule"]
    ok = R.compare(att["attendance_pct"], r["operator"], R.as_float(r["value"]))
    out = {"course_code": course_code, "attendance_pct": att["attendance_pct"], "threshold": f"{r['operator']} {r['value']}%",
           "result": "ELIGIBLE" if ok else "NOT_ELIGIBLE", "rule_id": r["rule_id"]}
    if not ok:
        out["shortfall_pct"] = round(R.as_float(r["value"]) - att["attendance_pct"], 2)
        cond = R.get_rule("max_condonation_pct", as_of, profile["programme"], profile["batch_year"])
        if cond["status"] == "ok":
            out["condonation_rule_id"] = cond["rule"]["rule_id"]
            out["condonation_possible"] = out["shortfall_pct"] <= R.as_float(cond["value"])
    return out


def check_supplementary_eligibility(student_id: str, course_code: str, as_of: str, profile: dict) -> dict:
    res = get_latest_result(student_id, course_code)
    if "error" in res:
        return {"course_code": course_code, "result": "UNKNOWN", "reason": res["error"]}
    rule = R.get_rule("supplementary_eligible_results", as_of, profile["programme"], profile["batch_year"])
    if rule["status"] != "ok":
        return {"course_code": course_code, "result": "UNDETERMINED", "reason": rule["decision"]}
    allowed = R.as_list(rule["value"])
    status = res["result"]
    if status in allowed:
        verdict = "ELIGIBLE"
    elif status == "PASS":
        verdict = "NOT_REQUIRED"
    else:
        verdict = "NOT_ELIGIBLE"
    return {"course_code": course_code, "latest_result": status, "total_marks": res.get("total_marks"),
            "max_marks": res.get("max_marks"), "eligible_results": allowed, "result": verdict,
            "rule_id": rule["rule"]["rule_id"]}


def check_placement_eligibility(student_id: str, as_of: str, profile: dict,
                                assume_cleared: list[str] | None = None) -> dict:
    """assume_cleared: course codes the student hypothetically clears (what-if)."""
    cg = R.get_rule("min_cgpa_placement", as_of, profile["programme"], profile["batch_year"])
    bl = R.get_rule("max_active_backlogs_placement", as_of, profile["programme"], profile["batch_year"])
    for rr in (cg, bl):
        if rr["status"] != "ok":
            return {"result": "UNDETERMINED", "reason": rr["decision"]}
    backlogs = int(profile["active_backlogs"])
    cleared = []
    for code in assume_cleared or []:
        if get_latest_result(student_id, code).get("result") in ("FAIL", "ABSENT", "DETAINED"):
            cleared.append(code)
    backlogs_after = max(0, backlogs - len(cleared))
    cgpa_ok = R.compare(float(profile["cgpa"]), cg["rule"]["operator"], R.as_float(cg["value"]))
    bl_ok = R.compare(backlogs_after, bl["rule"]["operator"], R.as_float(bl["value"]))
    out = {"cgpa": profile["cgpa"], "cgpa_threshold": f"{cg['rule']['operator']} {cg['value']}", "cgpa_ok": cgpa_ok,
           "active_backlogs": backlogs, "backlog_threshold": f"{bl['rule']['operator']} {bl['value']}",
           "backlogs_ok": bl_ok, "result": "ELIGIBLE" if (cgpa_ok and bl_ok) else "NOT_ELIGIBLE",
           "rule_ids": [cg["rule"]["rule_id"], bl["rule"]["rule_id"]]}
    if assume_cleared is not None:
        out.update({"scenario": "what_if", "assumed_cleared": cleared, "active_backlogs_after": backlogs_after})
    return out


def get_academic_summary(student_id: str, as_of: str) -> dict:
    """Used by the UI 'my records' panel and for summary questions."""
    profile = get_student_profile(student_id)
    if not profile:
        return {"error": "unknown student"}
    with connection() as conn:
        row = conn.execute("SELECT full_name, roll_number, graduation_year FROM students WHERE student_id=?",
                           (student_id,)).fetchone()
        name, roll, grad = row["full_name"], row["roll_number"], row["graduation_year"]
    rule = R.get_rule("min_attendance_pct", as_of, profile["programme"], profile["batch_year"])
    thr = R.as_float(rule["value"]) if rule["status"] == "ok" else None
    courses = []
    for c in student_courses(student_id):
        att = get_attendance(student_id, c["course_code"])
        res = get_latest_result(student_id, c["course_code"])
        pct = att.get("attendance_pct")
        courses.append({**c, "classes_held": att.get("classes_held"), "classes_attended": att.get("classes_attended"),
                        "attendance_pct": pct, "meets_threshold": (pct >= thr) if (pct is not None and thr is not None) else None,
                        "result": res.get("result"), "total_marks": res.get("total_marks")})
    return {"student": {**profile, "name": name, "batch": profile["batch_year"],
                        "roll_number": roll, "graduation_year": grad}, "courses": courses,
            "threshold_pct": thr, "rule_id": rule.get("rule", {}).get("rule_id")}
