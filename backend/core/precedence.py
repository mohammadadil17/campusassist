"""Annex A Source Precedence Policy, implemented as plain deterministic code.

The LLM may *notice* that two sources disagree; deciding which one wins is always done here.
"""
from __future__ import annotations

from datetime import date


def _d(s: str | None) -> str | None:
    s = (s or "").strip()
    return s or None


def is_effective(meta: dict, as_of: str) -> bool:
    """Step 1 (dates): effective_from <= as_of and (effective_to empty or >= as_of)."""
    start, end = _d(meta.get("effective_from")), _d(meta.get("effective_to"))
    return bool(start) and start <= as_of and (end is None or end >= as_of)


def is_upcoming(meta: dict, as_of: str) -> bool:
    start = _d(meta.get("effective_from"))
    return bool(start) and start > as_of


def _tokens(value: str | None) -> list[str]:
    return [t.strip() for t in (value or "").replace(",", ";").split(";") if t.strip()]


def programme_in_scope(scope: str | None, programme: str | None) -> bool:
    toks = _tokens(scope) or ["ALL"]
    if "ALL" in (t.upper() for t in toks) or not programme:
        return True
    p = programme.lower()
    # "B.Tech" covers "B.Tech CSE"; "B.Tech CSE" covers only itself.
    return any(p == t.lower() or p.startswith(t.lower() + " ") for t in toks)


def batch_in_scope(scope: str | None, batch: int | None) -> bool:
    toks = _tokens(scope) or ["ALL"]
    if "ALL" in (t.upper() for t in toks) or batch is None:
        return True
    for t in toks:
        try:
            if t.endswith("+") and batch >= int(t[:-1]):
                return True
            if "-" in t:
                lo, hi = (int(x) for x in t.split("-", 1))
                if lo <= batch <= hi:
                    return True
            if t.isdigit() and int(t) == batch:
                return True
        except ValueError:
            continue
    return False


def is_applicable(meta: dict, as_of: str, programme: str | None = None, batch: int | None = None) -> bool:
    """Annex A step 1: date window + programme/batch scope."""
    return (is_effective(meta, as_of)
            and programme_in_scope(meta.get("scope_programmes"), programme)
            and batch_in_scope(meta.get("scope_batches"), batch))


def superseding_doc(doc_id: str, section: str | None, sources: list[dict], as_of: str) -> dict | None:
    """Annex A step 2: return the effective level-1/2 source that explicitly supersedes
    `doc_id` (whole document) or `doc_id#section` (a clause or its sub-clauses), else None."""
    for src in sources:
        if src.get("doc_id") == doc_id or int(src.get("authority_level", 5)) > 2:
            continue
        if not is_effective(src, as_of):
            continue
        for tok in _tokens(src.get("supersedes")):
            target, _, clause = tok.partition("#")
            if target != doc_id:
                continue
            if not clause:
                return src
            if section and (str(section) == clause or str(section).startswith(clause + ".")):
                return src
    return None


def resolve(docs: list[dict], as_of: str) -> dict:
    """Resolve a set of *applicable* documents that disagree on the same point.

    Each doc dict needs doc_id, authority_level, effective_from, supersedes and optionally section.
    Returns {"resolved", "winner", "step", "reason", "overridden", "docs"}.
    """
    by_id: dict[str, dict] = {}
    for d in docs:
        by_id.setdefault(d["doc_id"], d)
    ids = list(by_id)
    reasons: list[str] = []
    remaining = list(ids)
    step = 1

    # Step 2: explicit supersession (only level 1/2 may supersede).
    for did in list(remaining):
        sec = by_id[did].get("section")
        sup = superseding_doc(did, sec, [by_id[i] for i in remaining], as_of)
        if sup is None:
            # The conflicting statement may sit in a cross-referencing clause (e.g. 7.3 repeats the 7.2 value):
            # a level-1/2 doc that explicitly supersedes part of this doc wins the conflict on that point.
            sup = next((by_id[i] for i in remaining if i != did and int(by_id[i]["authority_level"]) <= 2
                        and any(t.split("#")[0] == did for t in _tokens(by_id[i].get("supersedes")))), None)
        if sup and sup["doc_id"] in remaining:
            remaining.remove(did)
            step = 2
            reasons.append(f"{sup['doc_id']} explicitly supersedes {did}{'#' + str(sec) if sec else ''} "
                           f"(step 2: explicit supersession)")

    # Level-5 (unofficial) content can never override anything.
    if any(int(by_id[i]["authority_level"]) < 5 for i in remaining):
        for i in [i for i in remaining if int(by_id[i]["authority_level"]) == 5]:
            remaining.remove(i)
            reasons.append(f"{i} is unofficial (level 5) and cannot override other documents")

    if len(remaining) > 1:  # Step 3: authority
        best = min(int(by_id[i]["authority_level"]) for i in remaining)
        top = [i for i in remaining if int(by_id[i]["authority_level"]) == best]
        for i in remaining:
            if i not in top:
                reasons.append(f"{i} (level {by_id[i]['authority_level']}) is lower authority than "
                               f"level {best} (step 3: authority)")
                step = max(step, 3)
        remaining = top
    if len(remaining) > 1:  # Step 4: recency among equal authority
        latest = max(by_id[i]["effective_from"] for i in remaining)
        newest = [i for i in remaining if by_id[i]["effective_from"] == latest]
        for i in remaining:
            if i not in newest:
                reasons.append(f"{i} (effective {by_id[i]['effective_from']}) is older than {latest} "
                               f"at the same authority level (step 4: recency)")
                step = max(step, 4)
        remaining = newest

    if len(remaining) == 1:
        winner = remaining[0]
        return {"resolved": True, "winner": winner, "step": step, "docs": ids,
                "overridden": [i for i in ids if i != winner],
                "reason": "; ".join(reasons) or f"{winner} is the only applicable source"}
    return {"resolved": False, "winner": None, "step": 5, "docs": ids, "overridden": [],
            "reason": ("Sources " + ", ".join(remaining) + " have the same authority level and effective date "
                       "and neither supersedes the other (step 5: unresolved). Please contact the issuing office.")}


def today() -> str:
    return date.today().isoformat()
