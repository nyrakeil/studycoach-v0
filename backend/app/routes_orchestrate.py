# backend/app/routes_orchestrate.py

from typing import Optional, Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser
from app.core.legacy import legacy_user_id
from app.core.ratelimit import rate_limited
from app.database import get_db
from app.services.orchestrator_service import orchestrate_diagnose
from app.services.drill_service import fetch_memory_unit, build_drill_from_pattern


router = APIRouter(prefix="/orchestrate", tags=["orchestrate"])


class OrchestrateDiagnoseIn(BaseModel):
    user_id: Optional[str] = None  # deprecated: identity comes from the token (D-040)
    question_text: str
    user_answer: str
    correct_answer: Optional[str] = None

    language_pref: Optional[str] = Field(default="english")
    lite_mode: bool = Field(default=False)

    # ✅ Phase C (exam context light)
    exam_context: Optional[str] = Field(
        default="none",
        description="one of: none, general, jee, neet, bitsat, keam",
    )

    include_drill: bool = Field(default=True)


class AuditStep(BaseModel):
    step: str
    ms: float
    path: Optional[str] = None
    pattern_key: Optional[str] = None
    frequency: Optional[int] = None


class OrchestrateDiagnoseOut(BaseModel):
    path: str

    mistake_type: str
    root_cause: str
    corrected_reasoning: str
    one_example: str

    minimal_fix: str
    checklist: List[str]

    pattern_key: str
    pattern_frequency: int
    pattern_callout: Optional[str] = None

    # None when llm_fallback=True: fallback results are never persisted (A-002).
    attempt_id: Optional[str] = None
    memory_unit_id: Optional[str] = None

    drill: Optional[Dict[str, Any]] = None
    audit: List[AuditStep] = []

    # ✅ Phase C response
    lite_mode: bool = False
    exam_context: str = "none"
    exam_trap: Optional[str] = None

    # True when the diagnosis is the deterministic fallback, not LLM output.
    llm_fallback: bool = False
    fallback_reason: Optional[str] = None


@router.post("/diagnose", response_model=OrchestrateDiagnoseOut)
def orchestrate_diagnose_route(payload: OrchestrateDiagnoseIn, user: CurrentUser = Depends(rate_limited("learn")),
                               db: Session = Depends(get_db)):
    user_uuid = legacy_user_id(payload.user_id, user)

    # LLM failures become an explicit fallback result (llm_fallback=True).
    # DB errors and unexpected errors go to the app-level handlers in main.py,
    # which return a generic message (no exception text in the response).
    result, _, _ = orchestrate_diagnose(
        db=db,
        user_id=user_uuid,
        question_text=payload.question_text,
        user_answer=payload.user_answer,
        correct_answer=payload.correct_answer,
        language_pref=payload.language_pref,
        lite_mode=payload.lite_mode,
        include_drill=payload.include_drill,
        exam_context=payload.exam_context,
    )

    is_fallback = bool(result.get("llm_fallback", False))
    freq = int(result.get("pattern_frequency") or 0)
    callout = None
    if not is_fallback and freq >= 3:
        callout = f"Pattern detected: you’ve made this mistake {freq} times — we’ll kill it now."

    return OrchestrateDiagnoseOut(
        path=result["path"],
        mistake_type=result["mistake_type"],
        root_cause=result["root_cause"],
        corrected_reasoning=result["corrected_reasoning"],
        one_example=result["one_example"],
        minimal_fix=result["minimal_fix"],
        checklist=result.get("checklist") or [],
        pattern_key=result["pattern_key"],
        pattern_frequency=freq,
        pattern_callout=callout,
        attempt_id=result.get("attempt_id"),
        memory_unit_id=result.get("memory_unit_id"),
        drill=result.get("drill"),
        audit=result.get("audit") or [],
        lite_mode=bool(result.get("lite_mode", False)),
        exam_context=str(result.get("exam_context") or "none"),
        exam_trap=result.get("exam_trap"),
        llm_fallback=is_fallback,
        fallback_reason=result.get("fallback_reason"),
    )


class OrchestrateDrillIn(BaseModel):
    user_id: Optional[str] = None  # deprecated: identity comes from the token (D-040)
    pattern_key: Optional[str] = None
    memory_unit_id: Optional[str] = None

    language_pref: Optional[str] = Field(default="english")
    lite_mode: bool = Field(default=False)

    # ✅ Phase C
    exam_context: Optional[str] = Field(default="none")


@router.post("/drill", response_model=Dict[str, Any])
def orchestrate_drill(payload: OrchestrateDrillIn, user: CurrentUser = Depends(rate_limited("learn")),
                      db: Session = Depends(get_db)):
    user_uuid = legacy_user_id(payload.user_id, user)

    mu = fetch_memory_unit(
        db,
        user_id=user_uuid,
        memory_unit_id=payload.memory_unit_id,
        pattern_key=payload.pattern_key,
    )
    if not mu:
        raise HTTPException(status_code=404, detail="No matching memory_unit found for this user.")

    drill = build_drill_from_pattern(
        pattern_key=mu.pattern_key,
        pattern_summary=mu.summary or "",
        language_pref=payload.language_pref,
        lite_mode=payload.lite_mode,
        exam_context=payload.exam_context,
    )
    return drill
