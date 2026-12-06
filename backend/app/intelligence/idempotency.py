# Owner: A
"""
Request-level idempotency for POST /api/v1/learn (review M3, D-047).

The client sends `Idempotency-Key: <uuid>` (one key per user action, reused on retry).
The key is scoped to the user: unique (user_id, idempotency_key) on `attempts`
(migration 0003). X-Request-ID is NOT used for this: it is client-chosen, free text
and not user-scoped.

Protocol (each step is its own short transaction; no DB transaction is held open
during an LLM call):

1. claim()    INSERT attempts(... status='in_progress', claimed_at=now()) ON CONFLICT DO NOTHING.
              Committed immediately. Exactly one concurrent request wins.
2. If the insert lost, read the row and decide():
     different request_hash                     -> 409 idempotency_conflict (key reused for another request)
     completed / ungrounded / clarify           -> replay the stored response (no LLM call, no new evidence)
     in_progress and lease not expired          -> 409 request_in_progress + Retry-After
     failed, or in_progress with expired lease  -> reclaim() atomically, then run again
3. The workflow runs with no transaction open during LLM calls; its learning writes
   (assessment, attempt fields, observation, stats, trace, stored response) commit in one
   transaction whose attempt UPDATE is FENCED on the claimed attempt_count (finish()).
   A failure marks the attempt `failed` (fenced too; retryable with the same key).

A reclaimed attempt keeps its id, so memory writes stay idempotent on
(source_type='attempt', source_id=attempt_id). If the attempt already has a stored
diagnosis (crash after the learning commit), the retry reuses it instead of asking the
LLM again.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, Literal, Optional
from uuid import UUID

from sqlalchemy import text

# NOT an upper bound on the pipeline (fencing below keeps a slow live request from overwriting).
# Worst case per LLM task: 60 s timeout x 3 SDK attempts
# x 2 (repair retry) ~ 6 min, and learn has 2-3 tasks. A live-but-slow request can therefore
# be reclaimed. Required when wiring /learn (D-047): the terminal write is fenced on the
# attempt_count this request claimed (UPDATE ... WHERE attempt_count = :mine AND
# status = 'in_progress'); a request whose fence fails discards its result. Memory writes stay
# idempotent on (source_type, source_id[, misconception_id]) unique constraints.
LEASE_S = 180
REPLAYABLE = {"completed", "ungrounded", "clarify"}

Decision = Literal["replay", "conflict", "in_progress", "reclaim"]


def request_hash(payload: dict[str, Any]) -> str:
    """Stable hash of the request body (canonical JSON)."""
    canon = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def decide(*, existing_status: Optional[str], existing_hash: Optional[str], new_hash: str,
           claimed_at: Optional[datetime], now: datetime, lease_s: int = LEASE_S) -> Decision:
    if existing_hash != new_hash:
        return "conflict"
    if existing_status in REPLAYABLE:
        return "replay"
    if existing_status == "failed":
        return "reclaim"
    if existing_status == "in_progress":
        if claimed_at is None or now - claimed_at >= timedelta(seconds=lease_s):
            return "reclaim"
        return "in_progress"
    return "conflict"  # legacy or unknown status: never reuse


def retry_after_s(claimed_at: Optional[datetime], now: datetime, lease_s: int = LEASE_S) -> int:
    if claimed_at is None:
        return 1
    return max(1, int(lease_s - (now - claimed_at).total_seconds()) + 1)


# ---- SQL (needs migration 0003; used by the learn endpoint after the merge) ----------

_CLAIM = text("""
    INSERT INTO attempts (user_id, idempotency_key, request_hash, course_id, question_text, user_answer,
                          status, claimed_at, attempt_count)
    VALUES (:user_id, :key, :hash, :course_id, :question, :answer, 'in_progress', now(), 1)
    ON CONFLICT (user_id, idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING
    RETURNING id
""")

_READ = text("""
    SELECT id, status, request_hash, claimed_at, response, diagnosis_status
    FROM attempts WHERE user_id = :user_id AND idempotency_key = :key
""")

_RECLAIM = text("""
    UPDATE attempts SET status = 'in_progress', claimed_at = now(), attempt_count = coalesce(attempt_count, 0) + 1
    WHERE id = :id AND user_id = :user_id AND request_hash = :hash
      AND (status = 'failed' OR (status = 'in_progress' AND claimed_at < now() - make_interval(secs => :lease)))
    RETURNING attempt_count
""")

# The fenced terminal write: only the request holding the current claim (attempt_count) may
# finish an in-progress attempt. 0 rows -> the attempt was reclaimed or already finished.
_FINISH = text("""
    UPDATE attempts SET status = :status, concept_id = :concept_id, misconception_id = :misconception_id,
                        diagnosis_status = :diagnosis_status, confidence = :confidence, trace_id = :trace_id,
                        response = CAST(:response AS jsonb)
    WHERE id = :id AND user_id = :user_id AND attempt_count = :token AND status = 'in_progress'
    RETURNING id
""")


def claim(db, *, user_id: UUID, key: UUID, req_hash: str, course_id: str, question: str,
          answer: Optional[str]) -> Optional[UUID]:
    """Insert the in-progress attempt. Returns its id, or None if the key already exists. Commits."""
    row = db.execute(_CLAIM, {"user_id": user_id, "key": key, "hash": req_hash, "course_id": course_id,
                              "question": question, "answer": answer}).first()
    db.commit()
    return row[0] if row else None


def read(db, *, user_id: UUID, key: UUID) -> Optional[dict[str, Any]]:
    row = db.execute(_READ, {"user_id": user_id, "key": key}).mappings().first()
    db.commit()
    return dict(row) if row else None


def reclaim(db, *, attempt_id: UUID, user_id: UUID, req_hash: str, lease_s: int = LEASE_S) -> Optional[int]:
    """Atomically take over a failed or abandoned attempt. Returns this request's fencing token
    (the new attempt_count) if it won, else None. Commits."""
    row = db.execute(_RECLAIM, {"id": attempt_id, "user_id": user_id, "hash": req_hash, "lease": lease_s}).first()
    db.commit()
    return int(row[0]) if row else None


def finish(db, *, attempt_id: UUID, user_id: UUID, token: int, status: str, diagnosis: Any = None,
           trace_id: Optional[UUID] = None, response: Optional[dict] = None) -> bool:
    """Fenced terminal write inside the caller's transaction (no commit). False = claim lost."""
    d = diagnosis
    row = db.execute(_FINISH, {
        "id": attempt_id, "user_id": user_id, "token": token, "status": status,
        "concept_id": d.concept_id if d else None, "misconception_id": d.misconception_id if d else None,
        "diagnosis_status": d.status if d else None, "confidence": d.confidence if d else None,
        "trace_id": trace_id, "response": json.dumps(response) if response is not None else None}).first()
    return row is not None
