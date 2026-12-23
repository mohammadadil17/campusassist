"""SQLite schema (Annex C + source register + audit log) and connection helper."""
import sqlite3
from contextlib import contextmanager

from backend.core.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    student_id TEXT PRIMARY KEY CHECK (student_id GLOB 'S[0-9][0-9][0-9][0-9]'),
    full_name TEXT NOT NULL,
    programme TEXT NOT NULL,
    batch_year INTEGER NOT NULL,
    current_semester INTEGER NOT NULL CHECK (current_semester BETWEEN 1 AND 10),
    cgpa REAL NOT NULL CHECK (cgpa BETWEEN 0 AND 10),
    active_backlogs INTEGER NOT NULL CHECK (active_backlogs >= 0),
    roll_number TEXT UNIQUE,          -- optional institutional roll number (login alias)
    graduation_year INTEGER           -- optional
);
CREATE TABLE IF NOT EXISTS courses (
    course_code TEXT PRIMARY KEY,
    course_name TEXT NOT NULL,
    programme TEXT NOT NULL,
    semester INTEGER NOT NULL,
    credits INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS attendance (
    student_id TEXT NOT NULL REFERENCES students(student_id),
    course_code TEXT NOT NULL REFERENCES courses(course_code),
    classes_held INTEGER NOT NULL CHECK (classes_held > 0),
    classes_attended INTEGER NOT NULL CHECK (classes_attended >= 0 AND classes_attended <= classes_held),
    PRIMARY KEY (student_id, course_code)
);
CREATE TABLE IF NOT EXISTS results (
    student_id TEXT NOT NULL REFERENCES students(student_id),
    course_code TEXT NOT NULL REFERENCES courses(course_code),
    exam_session TEXT NOT NULL,
    exam_type TEXT NOT NULL CHECK (exam_type IN ('REGULAR','SUPPLEMENTARY')),
    internal_marks INTEGER,
    external_marks INTEGER,
    total_marks INTEGER,
    max_marks INTEGER NOT NULL,
    result TEXT NOT NULL CHECK (result IN ('PASS','FAIL','ABSENT','DETAINED')),
    PRIMARY KEY (student_id, course_code, exam_session, exam_type)
);
CREATE TABLE IF NOT EXISTS rule_registry (
    rule_id TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    parameter TEXT NOT NULL,
    operator TEXT NOT NULL,
    value TEXT NOT NULL,
    scope_programmes TEXT NOT NULL DEFAULT 'ALL',
    scope_batches TEXT NOT NULL DEFAULT 'ALL',
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    source_doc_id TEXT NOT NULL,
    source_section TEXT NOT NULL
);
-- Source Register (Annex B); also the metadata used by retrieval/precedence.
CREATE TABLE IF NOT EXISTS sources (
    doc_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    issuer TEXT,
    authority_level INTEGER NOT NULL CHECK (authority_level BETWEEN 1 AND 5),
    doc_type TEXT,
    version TEXT,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    supersedes TEXT,
    scope_programmes TEXT DEFAULT 'ALL',
    scope_batches TEXT DEFAULT 'ALL',
    provenance TEXT,
    retrieved_on TEXT,
    synthetic TEXT DEFAULT 'N',
    file_name TEXT,
    chunks_indexed INTEGER DEFAULT 0,
    ingested_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    trace_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    record_json TEXT NOT NULL
);
"""


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def connection():
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connection() as conn:
        conn.executescript(SCHEMA)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(students)")}
        for col, typ in (("roll_number", "TEXT"), ("graduation_year", "INTEGER")):  # migrate older DBs
            if col not in cols:
                conn.execute(f"ALTER TABLE students ADD COLUMN {col} {typ}")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_students_roll ON students(roll_number)")


if __name__ == "__main__":
    init_db()
    print(f"Initialised schema at {DB_PATH}")
