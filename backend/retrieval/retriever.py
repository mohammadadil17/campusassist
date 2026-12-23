"""ChromaDB retrieval (persistent, cosine space, all-MiniLM-L6-v2 embeddings)."""
import logging
import threading

from backend.core import config

log = logging.getLogger(__name__)

_lock = threading.Lock()
_client = None
_collection = None


def get_collection():
    """Cached singleton collection. Shared by ingestion so uploads are visible immediately."""
    global _client, _collection
    if _collection is not None:
        return _collection
    with _lock:
        if _collection is None:
            import chromadb
            from chromadb.utils import embedding_functions

            config.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
            _client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
            ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name=config.EMBED_MODEL)
            _collection = _client.get_or_create_collection(
                name=config.COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
                embedding_function=ef,
            )
            log.info("Chroma collection %r ready at %s (%d chunks)",
                     config.COLLECTION_NAME, config.CHROMA_DIR, _collection.count())
    return _collection


def reset_cache() -> None:
    """Forget the cached client/collection (used by tests that switch CHROMA_DIR)."""
    global _client, _collection
    with _lock:
        _client = None
        _collection = None


def search(query: str, top_k: int = config.TOP_K, where: dict | None = None) -> list[dict]:
    """Semantic search. Returns [{chunk_id, text, distance, score, **metadata}] best first."""
    if not query or not query.strip():
        return []
    col = get_collection()
    n = col.count()
    if n == 0:
        return []
    kwargs = {"query_texts": [query], "n_results": min(top_k, n)}
    if where:
        kwargs["where"] = where
    res = col.query(**kwargs)
    out = []
    for cid, doc, dist, meta in zip(res["ids"][0], res["documents"][0],
                                    res["distances"][0], res["metadatas"][0]):
        item = {"chunk_id": cid, "text": doc, "distance": float(dist), "score": round(1 - float(dist), 4)}
        item.update(meta or {})
        out.append(item)
    return out


def count() -> int:
    return get_collection().count()


def doc_chunk_count(doc_id: str) -> int:
    return len(get_collection().get(where={"doc_id": doc_id}, include=[])["ids"])


def delete_doc(doc_id: str) -> int:
    """Delete all chunks of a document. Returns number deleted."""
    col = get_collection()
    ids = col.get(where={"doc_id": doc_id}, include=[])["ids"]
    if ids:
        col.delete(ids=ids)
    return len(ids)


def health() -> bool:
    try:
        get_collection().count()
        return True
    except Exception as exc:
        log.error("Chroma health check failed: %s", exc)
        return False


# ---------------------------------------------------------------- re-ranking
_reranker = None


def get_reranker():
    """Cross-encoder (query, chunk) scorer; loaded once, reused across requests."""
    global _reranker
    with _lock:
        if _reranker is None:
            from sentence_transformers import CrossEncoder
            _reranker = CrossEncoder(config.RERANK_MODEL)
    return _reranker


def rerank(query: str, hits: list[dict]) -> list[dict]:
    """Re-score bi-encoder candidates with a cross-encoder and sort best-first.
    Adds `rerank_score` (logit; higher = more relevant) to each hit."""
    if not hits:
        return hits
    scores = get_reranker().predict([(query, h["text"]) for h in hits])
    for h, s in zip(hits, scores):
        h["rerank_score"] = round(float(s), 3)
    return sorted(hits, key=lambda h: h["rerank_score"], reverse=True)
