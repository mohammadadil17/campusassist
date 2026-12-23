"""Pydantic v2 request/response models for the fixed API contract (Section 6)."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

AnswerType = Literal["retrieved_fact", "calculated", "not_found", "clarification_needed", "refused", "conflict_flagged"]


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    as_of_date: str | None = Field(default=None, description="YYYY-MM-DD, defaults to today")

    @field_validator("as_of_date")
    @classmethod
    def _valid_date(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        date.fromisoformat(v)
        return v


class Citation(BaseModel):
    doc_id: str
    title: str | None = None
    section: str | None = None
    page: int | None = None
    version: str | None = None
    effective_from: str | None = None


class ToolInvocation(BaseModel):
    tool: str
    input: dict[str, Any] = {}
    output: Any = None


class AppliedRule(BaseModel):
    rule_id: str
    value: str
    source_doc_id: str
    source_section: str | None = None
    parameter: str | None = None


class AskResponse(BaseModel):
    trace_id: str
    answer: str
    answer_type: AnswerType
    citations: list[Citation] = []
    tools_invoked: list[ToolInvocation] = []
    applied_rules: list[AppliedRule] = []
    conflicts_detected: list[dict[str, Any]] = []
    upcoming_changes: list[dict[str, Any]] = []
    assumptions: list[str] = []
    explanation: str = ""
    as_of_date: str


class IngestResponse(BaseModel):
    doc_id: str
    chunks_indexed: int
    status: str
