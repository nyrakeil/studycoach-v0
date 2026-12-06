# Owner: B
"""
User- and course-filtered semantic retrieval (B-014; API_CONTRACTS §4.3, D-008).

Exact cosine search over the caller's own, non-quarantined chunks of READY documents that
were embedded with the current model. The SQL always contains user_id AND course_id
(DATABASE_SCHEMA §4); there is no code path that searches across users.

Failures (embedding model or DB down) raise RetrievalUnavailable: they are errors, never
an "insufficient" result, so the orchestrator takes its error branch and writes nothing.
"""
from __future__ import annotations

import logging
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.contracts.retrieval import RetrievalResult, RetrievalUnavailable, RetrievedChunk
from app.db.models_knowledge import Document, DocumentChunk
from app.knowledge.embeddings import Embedder, EmbeddingUnavailable, get_embedder
from app.knowledge.grounding import assess_sufficiency

logger = logging.getLogger(__name__)

MAX_K = 20


def retrieve(db: Session, *, user_id: UUID, course_id: str, query: str, k: int = 6,
             embedder: Optional[Embedder] = None) -> RetrievalResult:
    """`embedder` is a test seam (the API and orchestrator use the configured one)."""
    k = max(1, min(int(k), MAX_K))
    s = get_settings()
    try:
        emb = embedder or get_embedder()
        qvec = emb.embed_query(query)
    except EmbeddingUnavailable as e:
        raise RetrievalUnavailable("embedding unavailable") from e

    distance = DocumentChunk.embedding.cosine_distance(qvec)
    stmt = (
        select(DocumentChunk.id, DocumentChunk.document_id, Document.filename, DocumentChunk.page_start,
               DocumentChunk.page_end, DocumentChunk.content, (1 - distance).label("score"))
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.user_id == user_id, DocumentChunk.course_id == course_id,
               Document.user_id == user_id, Document.status == "ready",
               DocumentChunk.quarantined.is_(False), DocumentChunk.embedding_model == emb.model_id,
               DocumentChunk.embedding.is_not(None))
        .order_by(distance)
        .limit(k)
    )
    try:
        rows = db.execute(stmt).all()
    except SQLAlchemyError as e:
        logger.error("retrieval query failed: %s", type(e).__name__)
        raise RetrievalUnavailable("database unavailable") from e

    chunks = [RetrievedChunk(chunk_id=r.id, document_id=r.document_id, filename=r.filename,
                             page_start=r.page_start, page_end=r.page_end, text=r.content,
                             score=round(float(r.score), 4)) for r in rows]
    sufficient, reason = assess_sufficiency([c.score for c in chunks], tau1=s.retrieval_tau1, tau2=s.retrieval_tau2)
    return RetrievalResult(chunks=chunks, sufficient=sufficient, reason=reason,
                           top_score=chunks[0].score if chunks else None)
