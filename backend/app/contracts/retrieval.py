# Owner: B. Transcribed by A from API_CONTRACTS §4.3 for S-003; reviewed by B (S-003). Changes need A's 👍.
"""Retrieval and grounding contracts (API_CONTRACTS §4.3)."""
from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from app.contracts.common import ContractModel


class RetrievedChunk(ContractModel):
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_start: int
    page_end: int
    text: str
    score: float  # cosine similarity


class RetrievalResult(ContractModel):
    chunks: list[RetrievedChunk]
    sufficient: bool
    reason: Literal["ok", "no_documents", "low_similarity", "too_few_chunks"]
    top_score: Optional[float] = None


class Citation(ContractModel):
    chunk_id: UUID
    quote: Optional[str] = None


class CitationReport(ContractModel):
    status: Literal["grounded", "partially_grounded", "ungrounded"]
    valid: list[Citation]
    invalid: list[Citation]


class RetrievalUnavailable(RuntimeError):
    """retrieve() could not run (embedding model or database unavailable). This is a FAILURE,
    never an 'insufficient' result: callers take the error branch (API: 503 dependency_unavailable)
    and write no learning evidence. Additive (B, 2026-12-06)."""
