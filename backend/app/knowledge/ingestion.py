# Owner: B
"""
PDF ingestion (B-012; BLUEPRINT §8.5, ARCHITECTURE §6.1, §7.2).

Two phases:
  1. accept_upload() runs in the request: size, magic bytes, a cheap page count, per-user
     SHA-256 dedupe and quota; inserts documents(status=processing). The PDF bytes are
     NEVER stored (no course material at rest in our DB); they live in memory until phase 2.
  2. ingest_document() runs as a background task with its own session: pypdf text per page,
     page-aware chunks, injection screening, embeddings, one transaction that inserts all
     chunks and sets status=ready, or rolls them back and sets status=failed(error_code).

Uploaded PDFs are untrusted data: their text only ever reaches an LLM inside delimited
<course_material> blocks, and flagged chunks are quarantined (screening.py).
"""
from __future__ import annotations

import hashlib
import io
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.contracts.knowledge import DocumentOut
from app.db.models_knowledge import Course, Document, DocumentChunk
from app.knowledge.chunking import chunk_pages
from app.knowledge.embeddings import Embedder, EmbeddingUnavailable
from app.knowledge.screening import screen_text

logger = logging.getLogger(__name__)

STALE_PROCESSING = timedelta(minutes=15)  # D-024 #9
_FILENAME_BAD = re.compile(r"[\x00-\x1f\x7f/\\]+")


class UploadRejected(Exception):
    """Synchronous upload failure. `status`/`code` follow the v1 error table (API_CONTRACTS §1.1)."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass(frozen=True)
class AcceptedUpload:
    document: Document
    created: bool          # False = duplicate of an existing document (200, nothing to ingest)
    data: bytes


def safe_filename(name: Optional[str]) -> str:
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = _FILENAME_BAD.sub("_", base).strip(" .") or "document.pdf"
    return base[:200]


def _page_count(data: bytes) -> int:
    import pypdf

    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise UploadRejected(415, "unsupported_media_type", "Encrypted PDFs are not supported")
        return len(reader.pages)
    except UploadRejected:
        raise
    except Exception as e:
        raise UploadRejected(415, "unsupported_media_type", "The file could not be read as a PDF") from e


def accept_upload(db: Session, *, user_id: UUID, course_id: str, filename: Optional[str], data: bytes) -> AcceptedUpload:
    """Validate and register an upload. Commits the new row so the background task can see it."""
    s = get_settings()
    if not data:
        raise UploadRejected(400, "bad_request", "Empty file")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise UploadRejected(413, "payload_too_large", f"PDF larger than {s.max_upload_mb} MB")
    if b"%PDF-" not in data[:1024]:
        raise UploadRejected(415, "unsupported_media_type", "Not a PDF file")
    course = db.get(Course, course_id)
    if course is None:
        raise UploadRejected(404, "not_found", "Unknown course")

    sha = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Document).where(Document.user_id == user_id, Document.sha256 == sha))
    if existing is not None:
        return AcceptedUpload(existing, False, data)

    pages = _page_count(data)
    if pages > s.max_pdf_pages:
        raise UploadRejected(413, "payload_too_large", f"PDF has more than {s.max_pdf_pages} pages")
    count = db.scalar(select(func.count()).select_from(Document).where(Document.user_id == user_id)) or 0
    if count >= s.max_documents_per_user:
        raise UploadRejected(400, "bad_request", f"Document limit reached ({s.max_documents_per_user}); delete one first")

    doc = Document(user_id=user_id, course_id=course_id, filename=safe_filename(filename), sha256=sha,
                   byte_size=len(data), page_count=pages, status="processing")
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return AcceptedUpload(doc, True, data)


def extract_pages(data: bytes) -> list[str]:
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")
    return [(p.extract_text() or "") for p in reader.pages]


def _fail(db: Session, document_id: UUID, user_id: UUID, code: str) -> None:
    db.rollback()
    db.execute(update(Document).where(Document.id == document_id, Document.user_id == user_id)
               .values(status="failed", error_code=code, updated_at=func.now()))
    db.commit()


def ingest_document(db: Session, *, document_id: UUID, user_id: UUID, data: bytes, embedder: Embedder) -> str:
    """Phase 2. Returns the final status. Never raises for expected failures (they become status=failed)."""
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user_id))
    if doc is None or doc.status != "processing":
        return doc.status if doc else "missing"
    try:
        pages = extract_pages(data)
    except Exception:
        logger.warning("pdf parse failed for document %s", document_id)
        _fail(db, document_id, user_id, "parse_failed")
        return "failed"
    chunks = chunk_pages(pages)
    if not chunks:
        _fail(db, document_id, user_id, "no_text")  # e.g. a scanned PDF: no OCR in the MVP
        return "failed"
    screens = [screen_text(c.content) for c in chunks]
    try:
        # Quarantined chunks are embedded too: embedding_model/dim are NOT NULL (D-024 #10).
        vectors = embedder.embed_documents([c.content for c in chunks])
    except EmbeddingUnavailable:
        _fail(db, document_id, user_id, "embedding_failed")
        return "failed"
    try:
        for c, sc, vec in zip(chunks, screens, vectors):
            db.add(DocumentChunk(document_id=document_id, user_id=user_id, course_id=doc.course_id,
                                 chunk_index=c.chunk_index, page_start=c.page_start, page_end=c.page_end,
                                 content=c.content, token_count=c.token_count, embedding=vec,
                                 embedding_model=embedder.model_id, embedding_dim=embedder.dim,
                                 quarantined=sc.quarantined, screening_flags=list(sc.flags)))
        doc.status, doc.error_code, doc.page_count = "ready", None, len(pages)
        doc.updated_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        logger.exception("storing chunks failed for document %s", document_id)
        _fail(db, document_id, user_id, "storage_failed")
        return "failed"
    return "ready"


def run_ingestion_task(document_id: UUID, user_id: UUID, data: bytes) -> None:
    """Background-task entry point: own session, own embedder (FastAPI BackgroundTasks)."""
    from app.database import SessionLocal
    from app.knowledge.embeddings import get_embedder

    db = SessionLocal()
    try:
        try:
            embedder = get_embedder()
        except EmbeddingUnavailable:
            _fail(db, document_id, user_id, "embedding_failed")
            return
        ingest_document(db, document_id=document_id, user_id=user_id, data=data, embedder=embedder)
    finally:
        db.close()


# ---- read side ----------------------------------------------------------------------------

def expire_stale(db: Session, user_id: UUID) -> int:
    """Mark this user's documents stuck in 'processing' (e.g. after a restart) as failed (D-024 #9)."""
    cutoff = datetime.now(timezone.utc) - STALE_PROCESSING
    res = db.execute(update(Document)
                     .where(Document.user_id == user_id, Document.status == "processing", Document.updated_at < cutoff)
                     .values(status="failed", error_code="ingestion_interrupted", updated_at=func.now()))
    if res.rowcount:
        db.commit()
    return res.rowcount or 0


def _counts(db: Session, document_ids: list[UUID]) -> dict[UUID, tuple[int, int]]:
    if not document_ids:
        return {}
    rows = db.execute(select(DocumentChunk.document_id, func.count(),
                             func.count().filter(DocumentChunk.quarantined.is_(True)))
                      .where(DocumentChunk.document_id.in_(document_ids))
                      .group_by(DocumentChunk.document_id)).all()
    return {r[0]: (int(r[1]), int(r[2])) for r in rows}


def to_out(doc: Document, counts: tuple[int, int] = (0, 0)) -> DocumentOut:
    return DocumentOut(document_id=doc.id, course_id=doc.course_id, filename=doc.filename, status=doc.status,
                       error_code=doc.error_code, page_count=doc.page_count, chunk_count=counts[0],
                       flagged_chunk_count=counts[1], created_at=doc.created_at)


def list_documents(db: Session, *, user_id: UUID, course_id: Optional[str] = None) -> list[DocumentOut]:
    expire_stale(db, user_id)
    q = select(Document).where(Document.user_id == user_id)
    if course_id:
        q = q.where(Document.course_id == course_id)
    docs = list(db.scalars(q.order_by(Document.created_at.desc())))
    counts = _counts(db, [d.id for d in docs])
    return [to_out(d, counts.get(d.id, (0, 0))) for d in docs]


def get_document(db: Session, *, user_id: UUID, document_id: UUID) -> Optional[DocumentOut]:
    """None when missing OR owned by someone else (the API answers 404 for both)."""
    expire_stale(db, user_id)
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user_id))
    return to_out(doc, _counts(db, [doc.id]).get(doc.id, (0, 0))) if doc else None


def delete_document(db: Session, *, user_id: UUID, document_id: UUID) -> bool:
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user_id))
    if doc is None:
        return False
    db.delete(doc)  # chunks cascade (FK ON DELETE CASCADE)
    db.commit()
    return True
