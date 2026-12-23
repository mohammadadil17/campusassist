"""Rule-registry lookup. Every threshold a tool uses comes from here, never from constants."""
from __future__ import annotations

from backend.core import precedence
from backend.database.db import connection


def load_sources() -> list[dict]:
    with connection() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM sources")]


def _rule_doc(rule: dict, sources_by_id: dict[str, dict]) -> dict:
    src = sources_by_id.get(rule["source_doc_id"], {})
    return {"doc_id": rule["source_doc_id"], "section": rule["source_section"],
            "authority_level": int(src.get("authority_level") or 2),
            "effective_from": rule["effective_from"], "effective_to": rule.get("effective_to"),
            "supersedes": src.get("supersedes") or "", "rule_id": rule["rule_id"]}


def get_rule(parameter: str, as_of: str, programme: str | None = None, batch: int | None = None) -> dict:
    """Return the single applicable rule for `parameter` on `as_of` under Annex A.

    {"status": "ok", "rule": {...}, "value": str, "superseded": [...], "upcoming": [...], "decision": str}
    or {"status": "superseded_without_rule" | "conflict" | "missing", ...}
    """
    with connection() as conn:
        rules = [dict(r) for r in conn.execute("SELECT * FROM rule_registry WHERE parameter = ?", (parameter,))]
    sources = load_sources()
    by_id = {s["doc_id"]: s for s in sources}

    upcoming = [r for r in rules if precedence.is_upcoming(r, as_of)]
    applicable = [r for r in rules if precedence.is_applicable(r, as_of, programme, batch)]
    superseded, live = [], []
    for r in applicable:
        # Rule is dropped if its source document/clause (or the whole doc) was superseded by an effective
        # level-1/2 source, e.g. a newly ingested circular -- even if nobody updated the registry yet.
        sup = precedence.superseding_doc(r["source_doc_id"], r["source_section"], sources, as_of)
        if sup:
            superseded.append({"rule_id": r["rule_id"], "superseded_by": sup["doc_id"],
                               "reason": f"{sup['doc_id']} supersedes {r['source_doc_id']}#{r['source_section']} (step 2)"})
        else:
            live.append(r)

    base = {"parameter": parameter, "superseded": superseded,
            "upcoming": [{"rule_id": r["rule_id"], "value": r["value"], "effective_from": r["effective_from"],
                          "source_doc_id": r["source_doc_id"], "source_section": r["source_section"]} for r in upcoming]}
    if not live:
        if superseded:
            return {**base, "status": "superseded_without_rule",
                    "decision": "The registered rule was superseded by " + ", ".join(s["superseded_by"] for s in superseded)
                                + " but no replacement threshold has been registered."}
        return {**base, "status": "missing", "decision": f"No rule registered for {parameter} on {as_of}."}

    overridden = []
    if len(live) == 1:
        rule = live[0]
        decision = f"{rule['rule_id']} is the only applicable rule"
    else:
        res = precedence.resolve([_rule_doc(r, by_id) for r in live], as_of)
        if not res["resolved"]:
            return {**base, "status": "conflict", "candidates": live, "decision": res["reason"]}
        rule = next(r for r in live if r["source_doc_id"] == res["winner"])
        decision = res["reason"]
        overridden = [{"rule_id": r["rule_id"], "value": r["value"], "source_doc_id": r["source_doc_id"]}
                      for r in live if r is not rule]
    if superseded:
        decision = "; ".join([s["reason"] for s in superseded] + [decision])
    return {**base, "status": "ok", "rule": rule, "value": rule["value"], "decision": decision,
            "overridden": overridden}


def as_float(value: str) -> float:
    return float(str(value).strip().rstrip("%"))


def as_list(value: str) -> list[str]:
    return [v.strip().upper() for v in str(value).replace(";", ",").split(",") if v.strip()]


def compare(actual: float, operator: str, threshold: float) -> bool:
    ops = {">=": actual >= threshold, "<=": actual <= threshold, ">": actual > threshold,
           "<": actual < threshold, "=": actual == threshold, "==": actual == threshold}
    if operator not in ops:
        raise ValueError(f"Unsupported operator {operator}")
    return ops[operator]
