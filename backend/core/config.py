"""Central configuration. Everything is overridable by environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "university.db"))
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", DATA_DIR / "chroma"))
DOCS_DIR = Path(os.getenv("DOCS_DIR", DATA_DIR / "documents"))
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", DATA_DIR / "uploads"))
SOURCE_REGISTER_CSV = Path(os.getenv("SOURCE_REGISTER_CSV", DATA_DIR / "source_register.csv"))

COLLECTION_NAME = os.getenv("COLLECTION_NAME", "university_docs")
EMBED_MODEL = os.getenv("EMBED_MODEL", "all-MiniLM-L6-v2")
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "900"))        # characters
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
TOP_K = int(os.getenv("TOP_K", "6"))
# Chroma cosine distance above which a chunk is considered irrelevant (1 - cosine sim).
MAX_DISTANCE = float(os.getenv("MAX_DISTANCE", "0.65"))

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b-instruct")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "120"))
MOCK_LLM = os.getenv("MOCK_LLM", "false").lower() == "true"

NOT_FOUND_MESSAGE = "I could not find this information in the authorised university sources."

# Two-stage retrieval: bi-encoder recall (RERANK_CANDIDATES) -> cross-encoder precision (TOP_K).
RERANK = os.getenv("RERANK", "true").lower() == "true"
RERANK_MODEL = os.getenv("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
RERANK_CANDIDATES = int(os.getenv("RERANK_CANDIDATES", "20"))
RERANK_MIN_SCORE = float(os.getenv("RERANK_MIN_SCORE", "-9.0"))  # calibrated: answerable >= +3.2, unanswerable <= -10.2
RERANK_MAX_DISTANCE = float(os.getenv("RERANK_MAX_DISTANCE", "0.85"))  # looser recall gate when the cross-encoder decides

INSTITUTION_NAME = os.getenv("INSTITUTION_NAME", "Delhi Technological University")
