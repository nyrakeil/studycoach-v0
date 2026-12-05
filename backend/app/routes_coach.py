import logging
from typing import Optional, Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser
from app.core.legacy import legacy_user_id
from app.core.ratelimit import rate_limited
from app.database import get_db
from app.models import Attempt
from app.services.memory_service import get_recent_memories, upsert_memory_unit
from app.services.claude_service import diagnose_with_claude
from app.services.claude_json import ClaudeResponseError
from app.services.patterns import derive_pattern_key

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/coach", tags=["coach"])


class DiagnoseIn(BaseModel):
    user_id: Optional[str] = None  # deprecated: identity comes from the token (D-040)
    question_text: str
    user_answer: str
    correct_answer: Optional[str] = None


class DiagnoseOut(BaseModel):
    mistake_type: str
    root_cause: str
    corrected_reasoning: str
    one_example: str

    pattern_key: str
    pattern_frequency: int
    pattern_callout: Optional[str] = None

    attempt_id: str
    memory_unit_id: str


@router.post("/diagnose", response_model=DiagnoseOut)
def diagnose(payload: DiagnoseIn, user: CurrentUser = Depends(rate_limited("learn")),
             db: Session = Depends(get_db)):
    # 0) Identity from the verified token; LLM calls count against the per-user "learn" budget.
    user_uuid = legacy_user_id(payload.user_id, user)

    # 1) Retrieve recent memories (context for Claude)
    memories = get_recent_memories(db, user_uuid, limit=10)

    # 2) Call Claude. Every failure path raises before anything is saved.
    try:
        result: Dict[str, Any] = diagnose_with_claude(
            question_text=payload.question_text,
            user_answer=payload.user_answer,
            correct_answer=payload.correct_answer,
            memory_context=memories,
        )
    except ClaudeResponseError as e:
        # Refused / truncated / empty / non-JSON reply.
        raise HTTPException(status_code=502, detail=f"LLM response unusable: {e.reason}")
    except Exception as e:  # network / API errors; exception text is logged, never returned
        logger.warning("coach.diagnose: LLM call failed (%s)", type(e).__name__)
        raise HTTPException(status_code=503, detail="LLM unavailable")

    if not isinstance(result, dict):
        raise HTTPException(status_code=502, detail="LLM response unusable: invalid_schema")

    mu = result.get("memory_unit") or {}
    if isinstance(mu, dict) and isinstance(mu.get("metadata"), dict) and mu["metadata"].get("fallback"):
        # No-key placeholder from diagnose_with_claude: not a diagnosis, never persisted (A-002).
        raise HTTPException(status_code=503, detail="LLM unavailable: api_key_missing")

    required = ["mistake_type", "root_cause", "corrected_reasoning", "one_example", "memory_unit"]
    if any(k not in result for k in required) or not isinstance(mu, dict) or not all(
        isinstance(result[k], str) for k in required[:4]
    ):
        raise HTTPException(status_code=502, detail="LLM response unusable: invalid_schema")

    summary = mu.get("summary", "") or ""
    metadata = mu.get("metadata", {})
    if not isinstance(metadata, dict):
        metadata = {}

    # ✅ Phase 4: stable pattern_key (derived in code)
    pattern_key = derive_pattern_key(
        mistake_type=result["mistake_type"],
        root_cause=result.get("root_cause"),
    )

    # 3) Save Attempt
    attempt = Attempt(
        user_id=user_uuid,
        question_text=payload.question_text,
        user_answer=payload.user_answer,
        correct_answer=payload.correct_answer,
        diagnosis=result["corrected_reasoning"],
        mistake_type=result["mistake_type"],
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)

    # 4) Upsert MemoryUnit (increments frequency)
    memory_row = upsert_memory_unit(
        db=db,
        user_id=user_uuid,
        pattern_key=pattern_key,
        summary=summary,
        metadata=metadata,
    )

    freq = int(memory_row.frequency or 1)

    callout = None
    if freq >= 3:
        callout = f"You’ve made this type of mistake {freq} times recently — let’s fix it for good."

    return DiagnoseOut(
        mistake_type=result["mistake_type"],
        root_cause=result["root_cause"],
        corrected_reasoning=result["corrected_reasoning"],
        one_example=result["one_example"],
        pattern_key=pattern_key,
        pattern_frequency=freq,
        pattern_callout=callout,
        attempt_id=str(attempt.id),
        memory_unit_id=str(memory_row.id),
    )
