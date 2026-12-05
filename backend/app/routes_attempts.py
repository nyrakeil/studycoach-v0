import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Attempt

router = APIRouter(prefix="/attempts", tags=["attempts"])

class AttemptCreate(BaseModel):
    user_id: str
    question_text: str
    user_answer: Optional[str] = None
    correct_answer: Optional[str] = None

class AttemptResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    question_text: str
    user_answer: Optional[str]
    correct_answer: Optional[str]
    diagnosis: Optional[str]
    mistake_type: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True

def _parse_user_id(user_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(user_id)
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=400, detail="user_id must be a valid UUID")


@router.get("/test")
def test_db_connection(db: Session = Depends(get_db)):
    # DB errors are handled by the app-level SQLAlchemyError handler (generic 503).
    count = db.query(Attempt).count()
    return {"status": "connected", "attempts_count": count}

@router.post("/", response_model=AttemptResponse)
def create_attempt(payload: AttemptCreate, db: Session = Depends(get_db)):
    db_attempt = Attempt(
        user_id=_parse_user_id(payload.user_id),
        question_text=payload.question_text,
        user_answer=payload.user_answer,
        correct_answer=payload.correct_answer
    )
    db.add(db_attempt)
    db.commit()
    db.refresh(db_attempt)
    return db_attempt

@router.get("/", response_model=List[AttemptResponse])
def list_attempts(user_id: str, limit: int = Query(default=10, ge=1, le=100), db: Session = Depends(get_db)):
    user_uuid = _parse_user_id(user_id)
    rows = (
        db.query(Attempt)
        .filter(Attempt.user_id == user_uuid)
        .order_by(Attempt.created_at.desc())
        .limit(limit)
        .all()
    )
    return rows
