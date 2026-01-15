import uuid
from typing import Optional, Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Attempt
from app.services.memory_service import get_recent_memories, upsert_memory_unit
from app.services.claude_service import diagnose_with_claude

router = APIRouter(prefix="/coach", tags=["coach"])

class DiagnoseIn(BaseModel):
    user_id: str
    question_text: str
    user_answer: str
    correct_answer: Optional[str] = None

class DiagnoseOut(BaseModel):
    mistake_type: str
    root_cause: str
    corrected_reasoning: str
    one_example: str
    attempt_id: str
    memory_unit_id: str

@router.post("/diagnose", response_model=DiagnoseOut)
def diagnose(payload: DiagnoseIn, db: Session = Depends(get_db)):
    try:
        user_uuid = uuid.UUID(payload.user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="user_id must be a valid UUID")

    # 1) Retrieve recent memories
    memories = get_recent_memories(db, user_uuid, limit=10)

    # 2) Call Claude
    result: Dict[str, Any] = diagnose_with_claude(
        question_text=payload.question_text,
        user_answer=payload.user_answer,
        correct_answer=payload.correct_answer,
        memory_context=memories,
    )

    # Validate expected fields exist
    required = ["mistake_type", "root_cause", "corrected_reasoning", "one_example", "memory_unit"]
    for k in required:
        if k not in result:
            raise HTTPException(status_code=500, detail=f"Claude result missing key: {k}")

    mu = result["memory_unit"] or {}
    pattern_key = mu.get("pattern_key", "unknown_pattern")
    summary = mu.get("summary", "")
    metadata = mu.get("metadata", {}) if isinstance(mu.get("metadata", {}), dict) else {}

    # 3) Save Attempt
    attempt = Attempt(
        user_id=user_uuid,
        question_text=payload.question_text,
        user_answer=payload.user_answer,
        correct_answer=payload.correct_answer,
        diagnosis=result["corrected_reasoning"],   # keep the core reasoning here
        mistake_type=result["mistake_type"],
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)

    # 4) Upsert MemoryUnit
    memory_row = upsert_memory_unit(
        db=db,
        user_id=user_uuid,
        pattern_key=pattern_key,
        summary=summary,
        metadata=metadata,
    )

    return DiagnoseOut(
        mistake_type=result["mistake_type"],
        root_cause=result["root_cause"],
        corrected_reasoning=result["corrected_reasoning"],
        one_example=result["one_example"],
        attempt_id=str(attempt.id),
        memory_unit_id=str(memory_row.id),
    )
