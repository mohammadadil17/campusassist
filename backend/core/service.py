"""Runs the graph for one request and writes the audit record (R10)."""
from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone

from backend.core import config, precedence
from backend.core.graph import GRAPH
from backend.core.llm import LLMUsage
from backend.database.db import connection

log = logging.getLogger(__name__)


def ask(question: str, student_id: str | None, as_of: str | None) -> dict:
    t0 = time.perf_counter()
    trace_id = uuid.uuid4().hex[:12]
    as_of = as_of or precedence.today()
    usage = LLMUsage()
    try:
        st = GRAPH.invoke({"question": question.strip(), "as_of": as_of, "student_id": student_id, "usage": usage})
    except Exception:
        log.exception("graph failed trace=%s", trace_id)
        st = {"answer_type": "not_found", "answer": config.NOT_FOUND_MESSAGE,
              "explanation": "An internal error occurred; no answer could be grounded. See server logs for trace " + trace_id}
    latency_ms = round((time.perf_counter() - t0) * 1000)

    response = {
        "trace_id": trace_id,
        "answer": st.get("answer", config.NOT_FOUND_MESSAGE),
        "answer_type": st.get("answer_type", "not_found"),
        "citations": st.get("citations", []),
        "tools_invoked": [{"tool": t["tool"], "input": t["input"], "output": t["output"]} for t in st.get("tool_calls", [])],
        "applied_rules": st.get("applied_rules", []),
        "conflicts_detected": st.get("conflicts", []),
        "upcoming_changes": st.get("upcoming", []),
        "assumptions": st.get("assumptions", []),
        "explanation": st.get("explanation", ""),
        "as_of_date": as_of,
    }
    extra = st.get("audit_extra", {})
    audit = {
        "trace_id": trace_id,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "student_id": student_id,  # the only personal identifier stored; no names, no record contents beyond tool I/O
        "question": question,
        "as_of_date": as_of,
        "question_category": st.get("category"),
        "classifier": extra.get("classifier"),
        "sources_retrieved": extra.get("retrieved", []),
        "precedence_decision": st.get("precedence_decision"),
        "tools_invoked": [{"tool": t["tool"], "input": t["input"], "output": t["output"], "status": t["status"], "ms": t["ms"]}
                          for t in st.get("tool_calls", [])],
        "rules_applied": st.get("applied_rules", []),
        "conflicts_detected": st.get("conflicts", []),
        "injection_lines_removed": extra.get("injection_lines_removed", []),
        "citations": st.get("citations", []),
        "answer_type": response["answer_type"],
        "model": "mock" if config.MOCK_LLM else config.LLM_MODEL,
        **usage.as_dict(),
        "latency_ms": latency_ms,
    }
    with connection() as conn:
        conn.execute("INSERT INTO audit_log(trace_id, created_at, record_json) VALUES (?,?,?)",
                     (trace_id, audit["timestamp"], json.dumps(audit, default=str)))
    log.info("trace=%s type=%s category=%s latency=%sms llm_calls=%s", trace_id, response["answer_type"],
             st.get("category"), latency_ms, usage.calls)
    return response


def get_audit(trace_id: str) -> dict | None:
    with connection() as conn:
        row = conn.execute("SELECT record_json FROM audit_log WHERE trace_id = ?", (trace_id,)).fetchone()
    return json.loads(row[0]) if row else None
