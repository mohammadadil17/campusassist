"""Pydantic v2 models for the Source Register (Annex B) metadata."""
import logging
import re
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field, field_validator

log = logging.getLogger(__name__)

KNOWN_DOC_TYPES = {"regulation", "circular", "notice", "faq", "handbook", "unofficial"}
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _check_date(v):
    if v is None:
        return None
    v = str(v).strip()
    if not v:
        return None
    if not _DATE_RE.match(v):
        raise ValueError(f"date must be YYYY-MM-DD, got {v!r}")
    date.fromisoformat(v)  # raises on impossible dates
    return v


class RuleRow(BaseModel):
    rule_id: str
    description: str = ""
    parameter: str
    operator: str
    value: str
    scope_programmes: str = "ALL"
    scope_batches: str = "ALL"
    effective_from: str
    effective_to: Optional[str] = None
    source_doc_id: str = ""
    source_section: str = ""

    @field_validator("value", mode="before")
    @classmethod
    def _val(cls, v):
        return str(v)

    @field_validator("effective_from")
    @classmethod
    def _ef(cls, v):
        r = _check_date(v)
        if r is None:
            raise ValueError("effective_from is required")
        return r

    @field_validator("effective_to", mode="before")
    @classmethod
    def _et(cls, v):
        return _check_date(v)


class SourceMetadata(BaseModel):
    doc_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    issuer: str = ""
    authority_level: int = Field(ge=1, le=5)
    doc_type: str = "notice"
    version: str = "1.0"
    effective_from: str
    effective_to: Optional[str] = None
    supersedes: str = ""
    scope_programmes: str = "ALL"
    scope_batches: str = "ALL"
    provenance: str = ""
    retrieved_on: str = ""
    synthetic: str = "N"
    rules: list[RuleRow] = Field(default_factory=list)

    @field_validator("doc_id", "title", mode="before")
    @classmethod
    def _strip(cls, v):
        return str(v).strip() if v is not None else v

    @field_validator("issuer", "version", "provenance", "retrieved_on", mode="before")
    @classmethod
    def _str(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("authority_level", mode="before")
    @classmethod
    def _level(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return int(float(v))
        return v

    @field_validator("doc_type", mode="before")
    @classmethod
    def _dtype(cls, v):
        v = (str(v or "notice")).strip().lower()
        if v not in KNOWN_DOC_TYPES:
            log.warning("Unknown doc_type %r (kept as-is)", v)
        return v

    @field_validator("effective_from", mode="before")
    @classmethod
    def _ef(cls, v):
        r = _check_date(v)
        if r is None:
            raise ValueError("effective_from is required (YYYY-MM-DD)")
        return r

    @field_validator("effective_to", mode="before")
    @classmethod
    def _et(cls, v):
        return _check_date(v)

    @field_validator("supersedes", mode="before")
    @classmethod
    def _sup(cls, v):
        if v is None:
            return ""
        if isinstance(v, (list, tuple)):
            v = ";".join(str(x) for x in v)
        return ";".join(p.strip() for p in str(v).split(";") if p.strip())

    @field_validator("scope_programmes", "scope_batches", mode="before")
    @classmethod
    def _scope(cls, v):
        v = "" if v is None else str(v).strip()
        return v or "ALL"

    @field_validator("synthetic", mode="before")
    @classmethod
    def _syn(cls, v):
        v = ("" if v is None else str(v)).strip().upper()
        if v in ("Y", "YES", "TRUE", "1"):
            return "Y"
        return "N"

    @field_validator("rules", mode="before")
    @classmethod
    def _rules(cls, v):
        return v or []

    def chroma_metadata(self) -> dict:
        """Scalar-only metadata stored on every chunk (contract keys)."""
        return {
            "doc_id": self.doc_id,
            "title": self.title,
            "version": self.version,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to or "",
            "authority_level": int(self.authority_level),
            "doc_type": self.doc_type,
            "issuer": self.issuer,
            "scope_programmes": self.scope_programmes,
            "scope_batches": self.scope_batches,
            "supersedes": self.supersedes,
        }
