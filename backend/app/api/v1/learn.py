# Owner: A
"""
POST /api/v1/learn (API_CONTRACTS §3.5, A-021; idempotency D-047).

Wires the learn state machine (app.intelligence.orchestrator.run_learn) to the real
services of both engines: B's retrieval, citation validation, mastery, prerequisite graph
and assessment generation; A's diagnosis, explanation, memory and traces.

Request protocol:
- `Idempotency-Key: <uuid>` is required (one key per user action, reused on retry).
- The claim/replay/reclaim decision is A's idempotency module; the terminal write is fenced
  on the claim token, so a slow request that lost its claim can never overwrite the winner.
- Identity comes only from the verified token; the body has no user_id.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from app.contracts.orchestration import LearnRequest, LearnResponse
from app.core.auth import CurrentUser
from app.core.errors import APIError, not_found
from app.core.ratelimit import rate_limited
from app.core.request_id import request_id_from
from app.database import SessionLocal
from app.intelligence import idempotency as idem
from app.intelligence import memory, traces
from app.intelligence.orchestrator import LearnServices, LostClaim, run_learn

router = APIRouter(prefix="/api/v1", tags=["v1: learn"])


def _session():
    """A session whose objects survive commit(): run_learn commits to release the connection
    before each LLM call, and must not trigger a reload (= a new transaction) afterwards."""
    db = SessionLocal()
    db.expire_on_commit = False
    try:
        yield db
    finally:
        db.close()


def build_services(db: Any, *, attempt_id: UUID, token: int, request_id: str | None) -> LearnServices:
    from app.db.models_knowledge import Concept
    from app.knowledge import graph, grounding, retrieval
    from app.learning import assessment, mastery

    def record_attempt(db, *, user_id, course_id, request, status, diagnosis, trace_id, response):
        if not idem.finish(db, attempt_id=attempt_id, user_id=user_id, token=token, status=status,
                           diagnosis=diagnosis, trace_id=trace_id, response=response):
            raise LostClaim(str(attempt_id))
        return attempt_id

    def generate_assessment(db, **kw):
        # Load the concept, then release the connection: generate() finds it in the identity map
        # and opens a transaction only when it flushes the new item, after the LLM call.
        db.get(Concept, kw["concept_id"])
        db.commit()
        return assessment.generate(db, **kw)

    return LearnServices(
        retrieve=lambda db, **kw: retrieval.retrieve(db, **kw),
        validate_citations=grounding.validate_citations,
        get_mastery=mastery.get_mastery,
        weak_prerequisites=graph.weak_prerequisites,
        generate_assessment=generate_assessment,
        record_attempt=record_attempt,
        record_observation=memory.record_observation,
        learner_misconceptions=memory.learner_misconceptions,
        new_trace=lambda db, **kw: traces.TraceRecorder(db, request_id=request_id, **kw),
    )


def _in_progress(row: dict) -> APIError:
    secs = idem.retry_after_s(row.get("claimed_at"), datetime.now(timezone.utc))
    return APIError(409, "request_in_progress", "This request is still being processed. Retry shortly.",
                    headers={"Retry-After": str(secs)})


def _resolve_existing(db: Any, *, user_id: UUID, key: UUID, req_hash: str) -> tuple[Any, int | None]:
    """The key exists: replay, refuse, or take over. Returns (response or None, token or None)."""
    row = idem.read(db, user_id=user_id, key=key)
    if row is None:  # vanished between claim and read (cannot happen without deletes): treat as busy
        raise APIError(409, "request_in_progress", "Retry shortly.", headers={"Retry-After": "1"})
    decision = idem.decide(existing_status=row["status"], existing_hash=row["request_hash"], new_hash=req_hash,
                           claimed_at=row["claimed_at"], now=datetime.now(timezone.utc))
    if decision == "replay":
        return LearnResponse.model_validate(row["response"]), None
    if decision == "conflict":
        raise APIError(409, "idempotency_conflict",
                       "This Idempotency-Key was already used for a different request.")
    if decision == "in_progress":
        raise _in_progress(row)
    token = idem.reclaim(db, attempt_id=row["id"], user_id=user_id, req_hash=req_hash)
    if token is None:  # another retry won the takeover
        raise _in_progress(row)
    return row["id"], token


@router.post("/learn", response_model=LearnResponse)
def learn(req: LearnRequest, request: Request, idempotency_key: UUID = Header(alias="Idempotency-Key"),
          user: CurrentUser = Depends(rate_limited("learn")), db=Depends(_session)) -> LearnResponse:
    from app.db.models_knowledge import Course

    if db.get(Course, req.course_id) is None:
        raise not_found("Course")
    req_hash = idem.request_hash(req.model_dump(mode="json"))
    attempt_id = idem.claim(db, user_id=user.user_id, key=idempotency_key, req_hash=req_hash,
                            course_id=req.course_id, question=req.question, answer=req.student_answer)
    token: int | None = 1
    if attempt_id is None:
        found, token = _resolve_existing(db, user_id=user.user_id, key=idempotency_key, req_hash=req_hash)
        if token is None:
            return found  # replay of the stored response: no LLM call, no new writes
        attempt_id = found
    svc = build_services(db, attempt_id=attempt_id, token=token, request_id=request_id_from(request) or None)
    try:
        return run_learn(db, user_id=user.user_id, req=req, svc=svc)
    except LostClaim:
        # Another request took this attempt over while we were slow: serve its result if it is
        # done, otherwise tell the client to retry. Never reclaim here.
        row = idem.read(db, user_id=user.user_id, key=idempotency_key) or {}
        if row.get("status") in idem.REPLAYABLE and row.get("response"):
            return LearnResponse.model_validate(row["response"])
        raise _in_progress(row)
