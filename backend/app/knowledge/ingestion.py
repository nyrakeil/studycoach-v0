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

Hardening for the 512 MB / 0.1 CPU instance (INTEGRATION_PLAN §8.2, D-038):
  - one ingestion at a time per process (_INGEST_SLOT); queued ones stay 'processing' and
    heartbeat while they wait, so the stale check cannot expire them;
  - queued uploads wait on disk, not in memory: the bytes are spooled to a private temp file
    (PdfPayload.spool) that is read once at extraction and deleted; at most
    MAX_QUEUED_INGESTIONS may wait behind the running one (IngestQueue; more -> 429);
  - the PDF bytes are dropped right after text extraction (PdfPayload.take());
  - embeddings are computed in groups of HEARTBEAT_CHUNKS; after each group updated_at is
    bumped (only WHERE status='processing'), so a live ingest is never marked stale, and an
    ingest whose document was expired or deleted meanwhile stops early;
  - chunks are inserted in batches of INSERT_BATCH inside the one final transaction, which ends
    with a conditional UPDATE ... WHERE status='processing'. If the document is no longer
    processing (expired, deleted), the chunks are rolled back and the other state wins: no
    failed -> ready flip. Failure writes are conditional the same way.
  - Limitation: queued tasks occupy a threadpool thread while waiting (bounded by the queue cap).
    Lost on restart: expiry marks them failed, leftover spool files are swept on later uploads,
    and the user re-uploads. Process-local like the rate limiter: one worker only (D-043).

Uploaded PDFs are untrusted data: their text only ever reaches an LLM inside delimited
<course_material> blocks, and flagged chunks are quarantined (screening.py).
"""
from __future__ import annotations

import hashlib
import io
import logging
import re
import os
import tempfile
import threading
import time
from pathlib import Path
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional, Union
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.contracts.knowledge import DocumentOut
from app.db.models_knowledge import Course, Document, DocumentChunk
from app.knowledge.chunking import chunk_pages
from app.knowledge.embeddings import Embedder, EmbeddingUnavailable
from app.knowledge.screening import screen_text

logger = logging.getLogger(__name__)

STALE_PROCESSING = timedelta(minutes=15)  # D-031 #9
HEARTBEAT_CHUNKS = 16      # chunks per embedding group; ~30 s at 0.1 CPU, far below STALE_PROCESSING
INSERT_BATCH = 64          # chunk rows per INSERT inside the final transaction
QUEUE_HEARTBEAT_S = 60.0   # how often a queued ingestion refreshes updated_at while it waits
_INGEST_SLOT = threading.BoundedSemaphore(1)  # process-wide: one ingestion embeds at a time (D-038)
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


SPOOL_PREFIX = "upload-"
SPOOL_MAX_AGE_S = 2 * 3600  # leftovers of a crashed process (normal files live minutes)


def spool_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "studycoach-uploads"
    d.mkdir(mode=0o700, exist_ok=True)
    return d


def sweep_spool(max_age_s: float = SPOOL_MAX_AGE_S) -> int:
    """Delete spool files older than max_age_s (left behind by a crash or restart)."""
    removed, cutoff = 0, time.time() - max_age_s
    for f in spool_dir().glob(SPOOL_PREFIX + "*.pdf"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
                removed += 1
        except OSError:
            pass
    return removed


class PdfPayload:
    """Upload bytes for the background task, spooled to a private temp file (0600) so a queued
    upload holds no PDF bytes in memory. take() reads them once and deletes the file; discard()
    deletes it if the ingestion never got that far. Uploaded files are untrusted data; the file
    lives only on the instance's ephemeral disk, never in the database."""

    __slots__ = ("path",)

    def __init__(self, path: Union[str, Path]):
        self.path: Optional[Path] = Path(path)

    @classmethod
    def spool(cls, data: bytes) -> "PdfPayload":
        sweep_spool()
        fd, name = tempfile.mkstemp(prefix=SPOOL_PREFIX, suffix=".pdf", dir=spool_dir())
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
        return cls(name)

    def take(self) -> bytes:
        path, self.path = self.path, None
        if path is None:
            raise RuntimeError("PDF payload already consumed")
        try:
            return path.read_bytes()
        finally:
            path.unlink(missing_ok=True)

    def discard(self) -> None:
        path, self.path = self.path, None
        if path is not None:
            path.unlink(missing_ok=True)

    @property
    def consumed(self) -> bool:
        return self.path is None


class QueueFull(Exception):
    pass


class Reservation:
    """One place in the ingestion queue (running or waiting). release() is idempotent."""

    __slots__ = ("_queue", "_released")

    def __init__(self, queue: "IngestQueue"):
        self._queue, self._released = queue, False

    def release(self) -> None:
        if not self._released:
            self._released = True
            self._queue._release()


class IngestQueue:
    """Process-wide count of ingestions that are running or waiting for _INGEST_SLOT.
    reserve() fails once 1 running + MAX_QUEUED_INGESTIONS waiting are taken (D-038 amendment)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._n = 0

    def reserve(self) -> Reservation:
        cap = 1 + max(0, get_settings().max_queued_ingestions)
        with self._lock:
            if self._n >= cap:
                raise QueueFull(f"{self._n} ingestions in flight (cap {cap})")
            self._n += 1
        return Reservation(self)

    def _release(self) -> None:
        with self._lock:
            self._n = max(0, self._n - 1)

    def __len__(self) -> int:
        return self._n

    def reset(self) -> None:  # tests
        with self._lock:
            self._n = 0


INGEST_QUEUE = IngestQueue()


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


def _processing(document_id: UUID, user_id: UUID):
    return (Document.id == document_id, Document.user_id == user_id, Document.status == "processing")


def _status_of(db: Session, document_id: UUID, user_id: UUID) -> str:
    st = db.scalar(select(Document.status).where(Document.id == document_id, Document.user_id == user_id))
    return st or "missing"


def heartbeat(db: Session, document_id: UUID, user_id: UUID) -> bool:
    """Bump updated_at of a document that is still processing (own short transaction).
    False = it is no longer processing (expired, deleted): the caller stops."""
    res = db.execute(update(Document).where(*_processing(document_id, user_id)).values(updated_at=func.now()))
    db.commit()
    return bool(res.rowcount)


def _fail(db: Session, document_id: UUID, user_id: UUID, code: str) -> str:
    """processing -> failed(code). Never overwrites a state another actor already set. Returns the final status."""
    db.rollback()
    res = db.execute(update(Document).where(*_processing(document_id, user_id))
                     .values(status="failed", error_code=code, updated_at=func.now()))
    db.commit()
    return "failed" if res.rowcount else _status_of(db, document_id, user_id)


def ingest_document(db: Session, *, document_id: UUID, user_id: UUID, data: Union[bytes, PdfPayload],
                    embedder: Embedder) -> str:
    """Phase 2. Returns the final status. Never raises for expected failures (they become status=failed)."""
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user_id))
    if doc is None or doc.status != "processing":
        return doc.status if doc else "missing"
    course_id = doc.course_id
    if not heartbeat(db, document_id, user_id):  # it may have waited in the queue
        return _status_of(db, document_id, user_id)
    try:
        pdf = data.take() if isinstance(data, PdfPayload) else data
        data = None  # type: ignore[assignment]
        pages = extract_pages(pdf)
    except Exception:
        logger.warning("pdf parse failed for document %s", document_id)
        return _fail(db, document_id, user_id, "parse_failed")
    finally:
        pdf = None  # drop the bytes before the long embedding phase (§8.2)
    chunks = chunk_pages(pages)
    if not chunks:
        return _fail(db, document_id, user_id, "no_text")  # e.g. a scanned PDF: no OCR in the MVP
    page_count = len(pages)
    del pages
    screens = [screen_text(c.content) for c in chunks]

    vectors: list[list[float]] = []
    for i in range(0, len(chunks), HEARTBEAT_CHUNKS):
        try:
            # Quarantined chunks are embedded too: embedding_model/dim are NOT NULL (D-031 #10).
            vectors.extend(embedder.embed_documents([c.content for c in chunks[i:i + HEARTBEAT_CHUNKS]]))
        except EmbeddingUnavailable:
            return _fail(db, document_id, user_id, "embedding_failed")
        if not heartbeat(db, document_id, user_id):
            logger.info("document %s is no longer processing; ingestion abandoned", document_id)
            return _status_of(db, document_id, user_id)

    try:
        rows = ({"document_id": document_id, "user_id": user_id, "course_id": course_id,
                 "chunk_index": c.chunk_index, "page_start": c.page_start, "page_end": c.page_end,
                 "content": c.content, "token_count": c.token_count, "embedding": vec,
                 "embedding_model": embedder.model_id, "embedding_dim": embedder.dim,
                 "quarantined": sc.quarantined, "screening_flags": list(sc.flags)}
                for c, sc, vec in zip(chunks, screens, vectors))
        batch: list[dict] = []
        for row in rows:
            batch.append(row)
            if len(batch) >= INSERT_BATCH:
                db.execute(insert(DocumentChunk), batch)
                batch = []
        if batch:
            db.execute(insert(DocumentChunk), batch)
        res = db.execute(update(Document).where(*_processing(document_id, user_id))
                         .values(status="ready", error_code=None, page_count=page_count, updated_at=func.now()))
        if res.rowcount != 1:  # expired or deleted meanwhile: that state wins, our chunks go
            db.rollback()
            logger.info("document %s changed state during ingestion; chunks discarded", document_id)
            return _status_of(db, document_id, user_id)
        db.commit()
    except Exception:
        logger.exception("storing chunks failed for document %s", document_id)
        return _fail(db, document_id, user_id, "storage_failed")
    return "ready"


def acquire_ingest_slot(still_wanted: Callable[[], bool], poll_s: Optional[float] = None) -> bool:
    """Wait for the process-wide ingestion slot. While waiting, call still_wanted() every poll_s
    (default QUEUE_HEARTBEAT_S; it heartbeats the document); give up when it returns False.
    True = slot held: the caller must release it."""
    poll = QUEUE_HEARTBEAT_S if poll_s is None else poll_s
    while not _INGEST_SLOT.acquire(timeout=poll):
        if not still_wanted():
            return False
    return True


def mark_failed(db: Session, document_id: UUID, user_id: UUID, code: str) -> str:
    """processing -> failed(code) from outside the task (e.g. the upload could not be spooled)."""
    return _fail(db, document_id, user_id, code)


def run_ingestion_task(document_id: UUID, user_id: UUID, data: Union[bytes, PdfPayload],
                       reservation: Optional[Reservation] = None) -> None:
    """Background-task entry point: own session, own embedder (FastAPI BackgroundTasks).
    Only one runs at a time per process; the others wait as 'processing' (D-038). Always deletes
    the spool file and frees the queue place, whatever happens."""
    from app.database import SessionLocal
    from app.knowledge.embeddings import get_embedder

    try:
        _run_ingestion(SessionLocal, get_embedder, document_id, user_id, data)
    finally:
        if isinstance(data, PdfPayload):
            data.discard()
        if reservation is not None:
            reservation.release()


def _run_ingestion(session_factory, get_embedder, document_id: UUID, user_id: UUID,
                   data: Union[bytes, PdfPayload]) -> None:
    db = session_factory()
    try:
        if not acquire_ingest_slot(lambda: heartbeat(db, document_id, user_id)):
            logger.info("document %s left 'processing' while queued; not ingested", document_id)
            return
        try:
            try:
                embedder = get_embedder()
            except EmbeddingUnavailable:
                _fail(db, document_id, user_id, "embedding_failed")
                return
            ingest_document(db, document_id=document_id, user_id=user_id, data=data, embedder=embedder)
        finally:
            _INGEST_SLOT.release()
    finally:
        db.close()


# ---- read side ----------------------------------------------------------------------------

def expire_stale(db: Session, user_id: UUID) -> int:
    """Mark this user's documents stuck in 'processing' (e.g. after a restart) as failed (D-031 #9)."""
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
