import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.core.legacy import legacy_user_id
from app.database import get_db
from app.models import Attempt

router = APIRouter(prefix="/attempts", tags=["attempts"])

class AttemptCreate(BaseModel):
    user_id: Optional[str] = None  # deprecated: identity comes from the token (D-040)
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

@router.get("/test")
def test_db_connection(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    # Authenticated, and counts only the caller's rows (it used to expose the global count).
    # DB errors are handled by the app-level SQLAlchemyError handler (generic 503).
    count = db.query(Attempt).filter(Attempt.user_id == user.user_id).count()
    return {"status": "connected", "attempts_count": count}

@router.post("/", response_model=AttemptResponse)
def create_attempt(payload: AttemptCreate, user: CurrentUser = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    db_attempt = Attempt(
        user_id=legacy_user_id(payload.user_id, user),
        question_text=payload.question_text,
        user_answer=payload.user_answer,
        correct_answer=payload.correct_answer
    )
    db.add(db_attempt)
    db.commit()
    db.refresh(db_attempt)
    return db_attempt

@router.get("/", response_model=List[AttemptResponse])
def list_attempts(user_id: Optional[str] = None, limit: int = Query(default=10, ge=1, le=100),
                  user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    user_uuid = legacy_user_id(user_id, user)
    rows = (
        db.query(Attempt)
        .filter(Attempt.user_id == user_uuid)
        .order_by(Attempt.created_at.desc())
        .limit(limit)
        .all()
    )
    return rows
