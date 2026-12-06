# Owner: B
"""
Knowledge-engine HTTP API (B-017, B-025; API_CONTRACTS §3.2-§3.4). Every query is filtered by
the authenticated user; another user's document is a 404.
"""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.contracts.common import ContractModel
from app.contracts.knowledge import ConceptOut, DocumentOut
from app.contracts.retrieval import RetrievalResult, RetrievalUnavailable
from app.database import get_db
from app.db.models_knowledge import Course
from app.knowledge import graph, ingestion, retrieval
from app.learning import ports
from app.core.ratelimit import rate_limited_user_id
from app.learning.http import api_error, current_user_id, dependency_unavailable, not_found

router = APIRouter(prefix="/api/v1", tags=["knowledge"])

MAX_QUERY_CHARS = 4000


class SearchRequest(ContractModel):
    course_id: str = Field(min_length=1, max_length=64)
    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)
    k: int = Field(default=6, ge=1, le=20)


class MisconceptionBrief(ContractModel):
    misconception_id: str
    name: str


class ConceptDetail(ConceptOut):
    course_id: str
    prerequisites: list[dict] = []
    successors: list[dict] = []
    misconceptions: list[MisconceptionBrief] = []


# ---- documents (§3.2) ------------------------------------------------------------------

@router.post("/documents", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED,
             responses={200: {"model": DocumentOut, "description": "Duplicate: the existing document"}})
async def upload_document(background: BackgroundTasks, file: UploadFile, course_id: str = Form(...),
                          user_id: UUID = Depends(rate_limited_user_id("uploads")), db: Session = Depends(get_db)):
    # Queue place first (1 running + MAX_QUEUED_INGESTIONS waiting, process-wide; D-038 amendment),
    # so a full queue never leaves a 'processing' row behind. Released on every non-ingest path.
    try:
        reservation = ingestion.INGEST_QUEUE.reserve()
    except ingestion.QueueFull:
        api_error(429, "rate_limited", "Too many documents are being processed right now; try again in a few minutes",
                  {"Retry-After": "120"})
    handed_over = False
    try:
        limit = get_settings().max_upload_mb * 1024 * 1024
        data = await file.read(limit + 1)  # never read more than the limit + 1 byte
        try:
            accepted = ingestion.accept_upload(db, user_id=user_id, course_id=course_id,
                                               filename=file.filename or "document.pdf", data=data)
        except ingestion.UploadRejected as e:
            api_error(e.status, e.code, e.message)
        if not accepted.created:
            out = ingestion.get_document(db, user_id=user_id, document_id=accepted.document.id)
            return JSONResponse(status_code=200, content=out.model_dump(mode="json"))
        doc_id = accepted.document.id
        out = ingestion.to_out(accepted.document)
        try:
            # spooled to a private temp file: a queued upload holds no PDF bytes in memory
            payload = ingestion.PdfPayload.spool(accepted.data)
        except OSError:
            ingestion.mark_failed(db, doc_id, user_id, "storage_failed")
            dependency_unavailable("Upload storage")
        del data, accepted
        background.add_task(ingestion.run_ingestion_task, doc_id, user_id, payload, reservation)
        handed_over = True  # the task deletes the spool file and releases the place
        return out
    finally:
        if not handed_over:
            reservation.release()


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(course_id: Optional[str] = Query(default=None, max_length=64),
                   user_id: UUID = Depends(current_user_id), db: Session = Depends(get_db)):
    return ingestion.list_documents(db, user_id=user_id, course_id=course_id)


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: UUID, user_id: UUID = Depends(current_user_id), db: Session = Depends(get_db)):
    out = ingestion.get_document(db, user_id=user_id, document_id=document_id)
    if out is None:
        not_found("Document")
    return out


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_document(document_id: UUID, user_id: UUID = Depends(current_user_id), db: Session = Depends(get_db)):
    if not ingestion.delete_document(db, user_id=user_id, document_id=document_id):
        not_found("Document")
    return Response(status_code=204)


# ---- retrieval (§3.3) ------------------------------------------------------------------

@router.post("/retrieval/search", response_model=RetrievalResult)
def search(req: SearchRequest, user_id: UUID = Depends(current_user_id), db: Session = Depends(get_db)):
    if db.get(Course, req.course_id) is None:
        not_found("Course")
    try:
        return retrieval.retrieve(db, user_id=user_id, course_id=req.course_id, query=req.query, k=req.k)
    except RetrievalUnavailable:
        dependency_unavailable("Retrieval")


# ---- concepts (§3.4) -------------------------------------------------------------------

@router.get("/courses/{course_id}/concepts", response_model=list[ConceptOut])
def course_concepts(course_id: str, user_id: UUID = Depends(current_user_id), db: Session = Depends(get_db)):
    if db.get(Course, course_id) is None:
        not_found("Course")
    return [graph.concept_out(db, r.concept_id) for r in graph.list_concepts(db, course_id)]


@router.get("/concepts/{concept_id}", response_model=ConceptDetail)
def concept_detail(concept_id: str, user_id: UUID = Depends(current_user_id), db: Session = Depends(get_db)):
    c = graph.concept_out(db, concept_id)
    if c is None:
        not_found("Concept")
    course_id = concept_id.split(".", 1)[0]
    mis = [MisconceptionBrief(misconception_id=m.misconception_id, name=m.name)
           for m in ports.misconceptions_for_concept(course_id, concept_id)]
    return ConceptDetail(**c.model_dump(), course_id=course_id,
                         prerequisites=[r.model_dump() for r in graph.prerequisites(db, concept_id, 1)],
                         successors=[r.model_dump() for r in graph.successors(db, concept_id)],
                         misconceptions=mis)
