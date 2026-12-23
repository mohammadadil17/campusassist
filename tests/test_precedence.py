from backend.core import precedence as P

REG = {"doc_id": "ACAD-REG-2024", "authority_level": 1, "effective_from": "2024-07-01", "supersedes": "", "section": "7.2"}
CIRC = {"doc_id": "ACAD-2026-08", "authority_level": 2, "effective_from": "2026-08-01", "supersedes": "ACAD-REG-2024#7.2"}
FAQ = {"doc_id": "FAQ", "authority_level": 4, "effective_from": "2026-09-15", "supersedes": ""}
HA = {"doc_id": "HOSTEL-A", "authority_level": 3, "effective_from": "2026-07-01", "supersedes": ""}
HB = {"doc_id": "HOSTEL-B", "authority_level": 3, "effective_from": "2026-07-01", "supersedes": ""}


def test_worked_example_annex_a():
    r = P.resolve([REG, CIRC, FAQ], "2026-10-06")
    assert r["resolved"] and r["winner"] == "ACAD-2026-08"
    assert "step 2" in r["reason"] and "step 3" in r["reason"]


def test_unresolved_same_level_same_date():
    r = P.resolve([HA, HB], "2026-10-06")
    assert not r["resolved"] and r["step"] == 5


def test_recency_same_level():
    newer = {**HB, "effective_from": "2026-08-01"}
    r = P.resolve([HA, newer], "2026-10-06")
    assert r["winner"] == "HOSTEL-B" and r["step"] == 4


def test_not_yet_effective_and_scope():
    up = {"effective_from": "2027-01-15"}
    assert P.is_upcoming(up, "2026-12-21") and not P.is_effective(up, "2026-12-21")
    assert P.programme_in_scope("B.Tech", "B.Tech CSE")
    assert not P.programme_in_scope("B.Tech CSE", "B.Tech ECE")
    assert P.batch_in_scope("2023+", 2024) and not P.batch_in_scope("2023+", 2022)


def test_low_authority_cannot_supersede():
    notice = {**HA, "supersedes": "ACAD-REG-2024#7.2"}
    assert P.superseding_doc("ACAD-REG-2024", "7.2", [notice], "2026-10-06") is None
    assert P.superseding_doc("ACAD-REG-2024", "7.2", [CIRC], "2026-10-06")["doc_id"] == "ACAD-2026-08"
    assert P.superseding_doc("ACAD-REG-2024", "7.2", [CIRC], "2026-01-01") is None  # circular not yet effective
