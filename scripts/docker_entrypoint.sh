#!/usr/bin/env bash
# API container entrypoint: init DB + rules, load students (if empty), ingest docs, start API.
set -e
cd /app

echo "[entrypoint] Initialising database and seeding rule registry..."
python scripts/seed_rules.py

STUDENTS=$(python -c "
from backend.database.db import connection
try:
    with connection() as c:
        print(c.execute('SELECT COUNT(*) FROM students').fetchone()[0])
except Exception:
    print(0)
" 2>/dev/null || echo 0)
if [ "${STUDENTS:-0}" = "0" ]; then
    echo "[entrypoint] Loading synthetic students..."
    python scripts/load_students.py --dir data/synthetic_students
else
    echo "[entrypoint] Students already loaded (${STUDENTS})."
fi

echo "[entrypoint] Ingesting documents (skips already-ingested)..."
python scripts/ingest_all.py || echo "[entrypoint] WARNING: ingestion failed; API will still start."

echo "[entrypoint] Starting API..."
exec uvicorn backend.main:app --host 0.0.0.0 --port 8000
