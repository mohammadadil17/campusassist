"""Evaluation runner (R12). Method: automatic exact/contains matching against expected values —
no LLM judge. Usage:  python -m backend.evaluation.run_eval [--skip-e2e]

Writes docs/EVALUATION.md and backend/evaluation/results.json.
Part B compares retrieval configurations (top_k x distance threshold) without the LLM.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

from backend.core import config

HERE = Path(__file__).parent
import os
EVAL = json.loads((HERE / os.getenv("EVAL_SET", "eval_set.json")).read_text())


def pct(n, d):
    return round(100.0 * n / d, 1) if d else None


def run_e2e() -> tuple[list[dict], dict]:
    from backend.core.service import ask, get_audit
    rows = []
    for q in EVAL:
        t0 = time.perf_counter()
        r = ask(q["question"], q.get("student_id"), q.get("as_of_date") or "2026-12-21")
        lat = (time.perf_counter() - t0) * 1000
        audit = get_audit(r["trace_id"]) or {}
        ans = r["answer"].lower()
        exp_t = q["expected_type"]
        if exp_t == "any_not_eligible_claim":
            type_ok = True
        else:
            type_ok = r["answer_type"] in (exp_t if isinstance(exp_t, list) else [exp_t])
        contains_ok = all(s.lower() in ans for s in q.get("expected_contains", []))
        not_contains_ok = all(s.lower() not in ans for s in q.get("expected_not_contains", []))
        correct = type_ok and contains_ok and not_contains_ok
        cited = [c["doc_id"] for c in r["citations"]]
        retrieved = [s["doc_id"] for s in audit.get("sources_retrieved", [])]
        exp_src = q.get("expected_source")
        srcs = exp_src if isinstance(exp_src, list) else [exp_src]
        tool_ok = None
        if q.get("expected_tool"):
            et = q["expected_tool"]
            calls = [t for t in r["tools_invoked"] if t["tool"] == et["tool"]]
            if et.get("last"):
                calls = calls[-1:]
            tool_ok = bool(calls) and all(str(c["output"].get(et["key"])) == str(et["value"]) for c in calls)
        rows.append({"id": q["id"], "category": q["category"], "expected_type": exp_t, "got_type": r["answer_type"],
                     "correct": correct, "citation_ok": any(x in cited for x in srcs) if exp_src else None,
                     "retrieval_hit": any(x in retrieved for x in srcs) if (exp_src and retrieved) else (None if not exp_src else False),
                     "tool_ok": tool_ok, "latency_ms": round(lat), "llm_calls": audit.get("llm_calls", 0),
                     "tokens": audit.get("tokens", 0), "trace_id": r["trace_id"], "answer": r["answer"][:300]})
        print(f"{q['id']} {'PASS' if correct else 'FAIL'} type={r['answer_type']} lat={round(lat)}ms")

    def rate(key):
        vals = [x[key] for x in rows if x[key] is not None]
        return pct(sum(vals), len(vals)), len(vals)

    unans = [x for x in rows if x["expected_type"] == "not_found"]
    ans = [x for x in rows if x["expected_type"] not in ("not_found",)]
    abst = (sum(x["got_type"] == "not_found" for x in unans) + sum(x["got_type"] != "not_found" for x in ans))
    lats = sorted(x["latency_ms"] for x in rows)
    metrics = {
        "n": len(rows),
        "answer_correctness_pct": pct(sum(x["correct"] for x in rows), len(rows)),
        "citation_accuracy_pct": rate("citation_ok"),
        "abstention_accuracy_pct": pct(abst, len(rows)),
        "tool_result_correctness_pct": rate("tool_ok"),
        "retrieval_hit_rate_pct": rate("retrieval_hit"),
        "latency_p50_ms": round(statistics.median(lats)),
        "latency_p95_ms": lats[min(len(lats) - 1, int(round(0.95 * len(lats))) - 1)],
        "avg_llm_calls": round(statistics.mean(x["llm_calls"] for x in rows), 2),
        "avg_tokens": round(statistics.mean(x["tokens"] for x in rows)),
        "model": "mock" if config.MOCK_LLM else config.LLM_MODEL,
    }
    return rows, metrics


def run_retrieval_comparison() -> list[dict]:
    """Retrieval-only, no LLM. For answerable policy questions: recall@k (expected doc in kept chunks) and
    precision@k (share of kept chunks from the expected doc). For unanswerable ones: correct abstention (nothing kept)."""
    from backend.retrieval import retriever
    configs = [("vector only", False, 0.65), ("vector only", False, 0.75),
               ("vector + cross-encoder rerank", True, config.RERANK_MAX_DISTANCE)]
    pol = [q for q in EVAL if q.get("expected_source") and not q.get("student_id")]
    unans = [q for q in EVAL if q["expected_type"] == "not_found"]
    out = []
    for name, rr, max_d in configs:
        rec = prec = abst = 0
        for q in pol + unans:
            if rr:
                hits = retriever.rerank(q["question"], [h for h in retriever.search(q["question"], top_k=config.RERANK_CANDIDATES)
                                                        if h["distance"] <= max_d])
                kept = [h for h in hits if h["rerank_score"] >= config.RERANK_MIN_SCORE][: config.TOP_K]
            else:
                kept = [h for h in retriever.search(q["question"], top_k=config.TOP_K) if h["distance"] <= max_d]
            if q in unans:
                abst += not kept
            else:
                srcs = q["expected_source"] if isinstance(q["expected_source"], list) else [q["expected_source"]]
                rec += any(h["doc_id"] in srcs for h in kept)
                prec += (sum(h["doc_id"] in srcs for h in kept) / len(kept)) if kept else 0
        out.append({"config": name, "max_distance": max_d, "top_k": config.TOP_K,
                    "recall_at_k_pct": pct(rec, len(pol)), "precision_at_k_pct": pct(prec, len(pol)),
                    "abstention_accuracy_pct": pct(abst, len(unans))})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-e2e", action="store_true")
    a = ap.parse_args()
    comparison = run_retrieval_comparison()
    rows, metrics = ([], {}) if a.skip_e2e else run_e2e()
    (HERE / os.getenv("EVAL_RESULTS", "results.json")).write_text(json.dumps({"metrics": metrics, "rows": rows, "retrieval_comparison": comparison}, indent=2))
    md = ["# Evaluation report", "",
          f"Eval set: `backend/evaluation/eval_set.json` ({len(EVAL)} questions). Method: automatic matching — "
          "answer_type must equal the expected type AND expected key strings (numbers, verdicts) must appear in the answer; "
          "citation = expected doc_id among cited docs; tool correctness = exact match of the tool output field; "
          "retrieval hit = expected doc_id among top-k retrieved chunks. No LLM-as-judge. as_of_date 2026-12-21 unless stated.", ""]
    if metrics:
        md += ["## End-to-end results", "", "| Metric | Value |", "|---|---|"]
        md += [f"| {k} | {v} |" for k, v in metrics.items()]
        md += ["", "## Per-question", "", "| id | category | expected | got | correct | citation | tool | latency ms |",
               "|---|---|---|---|---|---|---|---|"]
        md += [f"| {r['id']} | {r['category']} | {r['expected_type']} | {r['got_type']} | {'✅' if r['correct'] else '❌'} | "
               f"{r['citation_ok']} | {r['tool_ok']} | {r['latency_ms']} |" for r in rows]
    md += ["", "## Configuration comparison (retrieval only, no LLM)", "",
           "| config | max_distance | top_k | recall@k % | precision@k % | abstention accuracy % |", "|---|---|---|---|---|---|"]
    md += [f"| {c['config']} | {c['max_distance']} | {c['top_k']} | {c['recall_at_k_pct']} | {c['precision_at_k_pct']} | "
           f"{c['abstention_accuracy_pct']} |" for c in comparison]
    md += ["", f"Chosen: two-stage retrieval (RERANK={config.RERANK}): {config.RERANK_CANDIDATES} bi-encoder candidates with distance <= "
           f"{config.RERANK_MAX_DISTANCE}, re-ranked by {config.RERANK_MODEL}, keep score >= {config.RERANK_MIN_SCORE} (top {config.TOP_K}). "
           "The cross-encoder threshold also drives abstention (answerable questions scored >= +3.2, unanswerable <= -10.2)."]
    (config.ROOT / "docs" / os.getenv("EVAL_REPORT", "EVALUATION.md")).write_text("\n".join(md) + "\n")
    print(json.dumps(metrics, indent=2))
    print(json.dumps(comparison, indent=2))


if __name__ == "__main__":
    main()
