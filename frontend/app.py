"""Streamlit UI for CampusAssist, the student services assistant.

Talks only to the FastAPI backend (API_URL). Never crashes on API errors.
"""
import json
import os
from datetime import date

import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
TIMEOUT = float(os.getenv("UI_TIMEOUT", "300"))

st.set_page_config(page_title="CampusAssist", page_icon="🎓", layout="wide")

BADGE_COLORS = {
    "retrieved_fact": "#1f77b4",
    "calculated": "#2ca02c",
    "not_found": "#7f7f7f",
    "clarification_needed": "#ff7f0e",
    "refused": "#d62728",
    "conflict_flagged": "#9467bd",
}

SAMPLE_QUESTIONS = [
    "What is the minimum attendance required to appear for end-semester exams?",
    "How do I apply for the supplementary exam?",
    "What is my attendance in Data Structures?",
    "Am I eligible for the supplementary exam in Data Structures?",
    "I failed Data Structures. If I pass the supplementary, will I be eligible for placement?",
    "What is the fee for the supplementary exam?",
    "What is the scholarship for studying in Antarctica?",
    "What is the hostel curfew time?",
    "Show me the attendance of S1002",
]


# ----------------------------------------------------------------------------- API helpers
def api_call(method: str, path: str, student_id: str | None = None, **kwargs):
    """Returns (data, error_message)."""
    headers = kwargs.pop("headers", {}) or {}
    if student_id:
        headers["X-Student-Id"] = student_id
    try:
        resp = requests.request(method, f"{API_URL}{path}", headers=headers,
                                timeout=kwargs.pop("timeout", TIMEOUT), **kwargs)
    except requests.RequestException as exc:
        return None, f"Cannot reach API at {API_URL}: {exc}"
    try:
        data = resp.json()
    except ValueError:
        data = {"raw": resp.text}
    if resp.status_code >= 400:
        detail = data.get("detail", data) if isinstance(data, dict) else data
        return None, f"API error {resp.status_code}: {detail}"
    return data, None


def badge(answer_type: str) -> str:
    color = BADGE_COLORS.get(answer_type, "#555")
    label = (answer_type or "unknown").replace("_", " ").upper()
    return (f"<span style='background:{color};color:white;padding:3px 10px;border-radius:12px;"
            f"font-size:0.8em;font-weight:600'>{label}</span>")


def render_response(resp: dict, key: str):
    st.markdown(badge(resp.get("answer_type", "")), unsafe_allow_html=True)
    st.markdown(resp.get("answer", ""))
    if resp.get("explanation"):
        st.caption(resp["explanation"])

    citations = resp.get("citations") or []
    if citations:
        with st.expander(f"📚 Citations ({len(citations)})", expanded=True):
            df = pd.DataFrame(citations)
            cols = [c for c in ["doc_id", "title", "section", "page", "version", "effective_from"] if c in df]
            st.dataframe(df[cols] if cols else df, hide_index=True, use_container_width=True)

    sections = [
        ("🛠️ Tools invoked", "tools_invoked"),
        ("📏 Applied rules", "applied_rules"),
        ("⚖️ Conflicts detected", "conflicts_detected"),
        ("📅 Upcoming changes", "upcoming_changes"),
    ]
    for title, field in sections:
        items = resp.get(field) or []
        if items:
            with st.expander(f"{title} ({len(items)})"):
                if field in ("applied_rules", "upcoming_changes"):
                    st.dataframe(pd.DataFrame(items), hide_index=True, use_container_width=True)
                else:
                    st.json(items)
    assumptions = resp.get("assumptions") or []
    if assumptions:
        with st.expander(f"💡 Assumptions ({len(assumptions)})"):
            for a in assumptions:
                st.markdown(f"- {a}")

    trace_id = resp.get("trace_id")
    if trace_id:
        c1, c2 = st.columns([3, 1])
        c1.caption(f"trace_id: `{trace_id}` · as_of_date: {resp.get('as_of_date', '-')}")
        if c2.button("View audit record", key=f"audit_{key}"):
            st.session_state[f"audit_data_{key}"] = api_call("GET", f"/audit/{trace_id}")
        if f"audit_data_{key}" in st.session_state:
            data, err = st.session_state[f"audit_data_{key}"]
            with st.expander("🔍 Audit record", expanded=True):
                if err:
                    st.error(err)
                else:
                    st.json(data)


# ----------------------------------------------------------------------------- sidebar
if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending_question" not in st.session_state:
    st.session_state.pending_question = None

with st.sidebar:
    INSTITUTION = os.getenv("INSTITUTION_NAME", "Delhi Technological University")
    st.title("🎓 CampusAssist")
    st.caption(INSTITUTION)
    student_id = st.text_input("Student ID or roll number", value=os.getenv("DEFAULT_STUDENT_ID", "S1001"),
                               help="Simulated login, e.g. S1001 or 23/CSE/01. Leave blank to act as anonymous user.").strip().upper()
    as_of = st.date_input("As-of date", value=date.today(),
                          help="Rules/documents are evaluated as effective on this date.")
    if st.button("Clear chat"):
        st.session_state.messages = []
        st.rerun()

    st.subheader("System health")
    health, herr = api_call("GET", "/health", timeout=10)
    if herr:
        st.error(herr)
    else:
        overall = health.get("status", "unknown")
        st.markdown(f"Overall: {'🟢' if overall in ('ok', 'healthy') else '🟠'} **{overall}**")
        for comp, val in (health.get("components") or {}).items():
            status = val.get("status") if isinstance(val, dict) else val
            ok = str(status).lower() in ("ok", "up", "healthy", "true", "mock")
            st.markdown(f"{'🟢' if ok else '🔴'} {comp}: `{status}`")

    st.subheader("My records")
    if not student_id:
        st.info("Enter a student ID to view records.")
    else:
        summary, serr = api_call("GET", "/students/me/summary", student_id=student_id,
                                 params={"as_of_date": as_of.isoformat()}, timeout=30)
        if serr:
            st.warning(serr)
        else:
            stu = summary.get("student") or {}
            st.markdown(f"**{stu.get('name', student_id)}** · {stu.get('programme', '')}")
            details = [f"Roll no. {stu['roll_number']}" if stu.get("roll_number") else stu.get("student_id", ""),
                       f"Batch {stu.get('batch', '')}",
                       f"Class of {stu['graduation_year']}" if stu.get("graduation_year") else ""]
            st.caption(" · ".join(d for d in details if d))
            m1, m2 = st.columns(2)
            m1.metric("CGPA", stu.get("cgpa", "-"))
            m2.metric("Backlogs", stu.get("active_backlogs", "-"))
            st.caption(f"Attendance threshold: {summary.get('threshold_pct', '-')}% "
                       f"(rule {summary.get('rule_id', '-')})")
            courses = summary.get("courses") or []
            if courses:
                df = pd.DataFrame(courses)
                cols = [c for c in ["course_code", "course_name", "attendance_pct", "meets_threshold",
                                    "result", "total_marks"] if c in df]
                st.dataframe(df[cols], hide_index=True, use_container_width=True)

# ----------------------------------------------------------------------------- main tabs
tab_chat, tab_docs, tab_samples = st.tabs(["💬 Chat", "📄 Documents", "❓ Sample questions"])

with tab_samples:
    st.markdown("Click a question to send it to the assistant (switch to the **Chat** tab to see the answer).")
    for i, q in enumerate(SAMPLE_QUESTIONS):
        if st.button(q, key=f"sample_{i}", use_container_width=True):
            st.session_state.pending_question = q
            st.success("Question sent — open the Chat tab.")

with tab_docs:
    st.subheader("Upload a document")
    with st.form("ingest_form", clear_on_submit=False):
        up = st.file_uploader("Document (PDF, DOCX, TXT, MD or image — scanned files are OCR-ed)", type=["pdf", "txt", "md", "docx", "png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp"])
        c1, c2, c3 = st.columns(3)
        doc_id = c1.text_input("Document ID *", placeholder="e.g. ACAD-2027-02")
        title = c2.text_input("Title *")
        issuer = c3.text_input("Issuer *", value="Office of the Dean (Academics)")
        c4, c5, c6 = st.columns(3)
        authority_level = c4.selectbox("Authority level", [1, 2, 3, 4, 5], index=1,
                                       help="1 = Regulation (highest) … 5 = lowest")
        doc_type = c5.selectbox("Document type", ["regulation", "circular", "notice", "faq", "policy", "other"],
                                index=1)
        version = c6.text_input("Version", value="1.0")
        c7, c8, c9 = st.columns(3)
        eff_from = c7.date_input("Effective from", value=date.today())
        has_to = c8.checkbox("Has end date")
        eff_to = c9.date_input("Effective to", value=date.today(), disabled=not has_to)
        supersedes = st.text_input("Supersedes (e.g. ACAD-REG-2024#7.2, comma-separated)")
        c10, c11 = st.columns(2)
        scope_prog = c10.text_input("Scope programmes", value="ALL")
        scope_batch = c11.text_input("Scope batches", value="ALL")
        c12, c13 = st.columns(2)
        provenance = c12.text_input("Provenance", value="Uploaded via UI")
        synthetic = c13.selectbox("Synthetic", ["Y", "N"])
        submitted = st.form_submit_button("Ingest document")
    if submitted:
        if not up or not doc_id.strip() or not title.strip():
            st.error("File, Document ID and Title are required.")
        else:
            meta = {
                "doc_id": doc_id.strip(), "title": title.strip(), "issuer": issuer.strip(),
                "authority_level": int(authority_level), "doc_type": doc_type, "version": version.strip(),
                "effective_from": eff_from.isoformat(),
                "effective_to": eff_to.isoformat() if has_to else "",
                "supersedes": supersedes.strip(), "scope_programmes": scope_prog.strip() or "ALL",
                "scope_batches": scope_batch.strip() or "ALL", "provenance": provenance.strip(),
                "retrieved_on": date.today().isoformat(), "synthetic": synthetic,
            }
            with st.spinner("Ingesting (extracting, chunking, embedding)…"):
                res, err = api_call("POST", "/ingest",
                                    files={"file": (up.name, up.getvalue(), up.type or "application/octet-stream")},
                                    data={"metadata": json.dumps(meta)})
            if err:
                st.error(err)
            else:
                st.success(f"Ingested {res.get('doc_id')}: {res.get('chunks_indexed')} chunks "
                           f"({res.get('status')})")

    st.subheader("Source register")
    sources, serr = api_call("GET", "/sources", timeout=30)
    if serr:
        st.error(serr)
    elif sources:
        rows = sources.get("sources", sources) if isinstance(sources, dict) else sources
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    else:
        st.info("No documents ingested yet.")

with tab_chat:
    st.markdown("Ask about academic regulations, attendance, exams, placement, fees or hostel rules. "
                "Answers are grounded in authorised university documents with citations.")
    for idx, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["content"])
            elif msg.get("error"):
                st.error(msg["error"])
            else:
                render_response(msg["response"], key=str(idx))

question = st.chat_input("Ask a question…")
if not question and st.session_state.pending_question:
    question = st.session_state.pending_question
    st.session_state.pending_question = None

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.spinner("Thinking…"):
        resp, err = api_call("POST", "/ask", student_id=student_id or None,
                             json={"question": question, "as_of_date": as_of.isoformat()})
    if err:
        st.session_state.messages.append({"role": "assistant", "error": err})
    else:
        st.session_state.messages.append({"role": "assistant", "response": resp})
    st.rerun()
