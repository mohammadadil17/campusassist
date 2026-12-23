"""Thin Ollama client with JSON-schema output, validation/retry and token accounting.

MOCK_LLM=true makes every call return None so callers use their deterministic fallback.
"""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from backend.core import config

log = logging.getLogger(__name__)


class LLMUsage:
    """Per-request counters, stored in the audit record."""

    def __init__(self) -> None:
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def as_dict(self) -> dict:
        return {"llm_calls": self.calls, "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens, "tokens": self.tokens}


def chat_json(system: str, user: str, schema: dict, usage: LLMUsage,
              retries: int = 2, temperature: float = 0.0) -> dict | None:
    """Ask the model for JSON matching `schema`. Returns dict or None (caller falls back)."""
    if config.MOCK_LLM:
        return None
    payload = {
        "model": config.LLM_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "format": schema,
        "stream": False,
        "options": {"temperature": temperature, "num_ctx": 4096},
    }
    for attempt in range(retries + 1):
        try:
            r = httpx.post(f"{config.OLLAMA_URL}/api/chat", json=payload, timeout=config.LLM_TIMEOUT)
            r.raise_for_status()
            data = r.json()
            usage.calls += 1
            usage.prompt_tokens += int(data.get("prompt_eval_count") or 0)
            usage.completion_tokens += int(data.get("eval_count") or 0)
            out = json.loads(data["message"]["content"])
            missing = [k for k in schema.get("required", []) if k not in out]
            if missing:
                raise ValueError(f"missing keys {missing}")
            return out
        except Exception as exc:  # network, JSON or schema problems -> retry then fall back
            log.warning("LLM call failed (attempt %s): %s", attempt + 1, exc)
    return None


def health() -> dict[str, Any]:
    if config.MOCK_LLM:
        return {"ok": True, "mode": "mock"}
    try:
        r = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=3)
        models = [m["name"] for m in r.json().get("models", [])]
        return {"ok": config.LLM_MODEL in models, "model": config.LLM_MODEL, "available": models}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
