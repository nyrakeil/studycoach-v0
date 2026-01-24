# backend/app/services/orchestrator_service.py

import uuid
import time
from typing import Any, Dict, Optional, Tuple, List

from sqlalchemy.orm import Session

from app.models import Attempt
from app.services.memory_service import get_recent_memories, upsert_memory_unit
from app.services.patterns import derive_pattern_key
from app.services.claude_json import call_claude_json
from app.services.drill_service import build_drill_from_pattern


def _now_ms() -> float:
    return time.perf_counter() * 1000.0


def router_decide_path(correct_answer: Optional[str]) -> str:
    return "with_correct_answer" if (correct_answer and correct_answer.strip()) else "infer_correct_answer"


def diagnosis_agent(
    *,
    question_text: str,
    user_answer: str,
    correct_answer: Optional[str],
    memories_text: str,
    language_pref: Optional[str],
    lite_mode: bool,
) -> Dict[str, Any]:
    system = (
        "You are Study Coach Diagnosis Agent.\n"
        "You MUST output ONLY valid JSON. No markdown. No commentary.\n"
        "Diagnose the student's answer precisely.\n"
    )

    required_schema = {
        "mistake_type": "string",
        "root_cause": "string",
        "corrected_reasoning": "string",
        "one_example": "string",
        "memory_unit": {
            "summary": "string",
            "metadata": "object",
        },
    }

    style_rules = "Very short." if lite_mode else "Concise but complete."

    prompt = (
        f"Return ONLY JSON matching this schema:\n{required_schema}\n\n"
        f"STYLE: {style_rules}\n"
        f"LANGUAGE_PREFERENCE: {language_pref or 'english'}\n\n"
        f"RECENT_MEMORY:\n{memories_text or 'None'}\n\n"
        f"QUESTION:\n{question_text}\n\n"
        f"USER_ANSWER:\n{user_answer}\n\n"
        f"CORRECT_ANSWER:\n{correct_answer or 'NOT PROVIDED'}\n\n"
        "Rules:\n"
        "1) If CORRECT_ANSWER is missing, infer the likely correct approach and clearly mention uncertainty.\n"
        "2) mistake_type must be a short label (e.g., concept_gap, algebra_error, misread_question).\n"
        "3) memory_unit.summary should be a short reusable summary of the mistake pattern.\n"
        "4) memory_unit.metadata can include small structured hints (e.g., topic='algebra').\n"
    )

    return call_claude_json(system=system, prompt=prompt, max_tokens=700, temperature=0.2)


def tutor_agent(
    *,
    question_text: str,
    corrected_reasoning: str,
    mistake_type: str,
    language_pref: Optional[str],
    lite_mode: bool,
) -> Dict[str, Any]:
    system = (
        "You are Study Coach Tutor Agent.\n"
        "You MUST output ONLY valid JSON. No markdown. No commentary.\n"
        "Goal: give a minimal fix and a 2-step checklist to avoid repeating the mistake.\n"
    )

    required_schema = {
        "minimal_fix": "string",
        "checklist": ["string"],
    }

    style_rules = "Ultra short." if lite_mode else "Short and practical."

    prompt = (
        f"Return ONLY JSON matching this schema:\n{required_schema}\n\n"
        f"STYLE: {style_rules}\n"
        f"LANGUAGE_PREFERENCE: {language_pref or 'english'}\n\n"
        f"QUESTION:\n{question_text}\n\n"
        f"MISTAKE_TYPE:\n{mistake_type}\n\n"
        f"CORRECTED_REASONING:\n{corrected_reasoning}\n\n"
        "Make the minimal fix feel like a quick coaching message.\n"
        "Checklist should be 2–4 bullets max.\n"
    )

    data = call_claude_json(system=system, prompt=prompt, max_tokens=450, temperature=0.2)

    if not isinstance(data, dict) or "minimal_fix" not in data:
        return {
            "minimal_fix": "Focus on the key rule, then redo the steps once cleanly.",
            "checklist": ["Restate the equation/rule.", "Apply the correct operation carefully."],
        }

    return data


def orchestrate_diagnose(
    db: Session,
    *,
    user_id: uuid.UUID,
    question_text: str,
    user_answer: str,
    correct_answer: Optional[str],
    language_pref: Optional[str],
    lite_mode: bool,
    include_drill: bool,
) -> Tuple[Dict[str, Any], Attempt, Any]:

    audit: List[Dict[str, Any]] = []
    t0 = _now_ms()

    # 1) Memory retrieval
    s = _now_ms()
    memories = get_recent_memories(db, user_id, limit=10)
    memories_text = "\n".join([f"- {m.get('pattern_key')}: {m.get('summary')}" for m in memories]) or "None"
    audit.append({"step": "memory_retrieval", "ms": round(_now_ms() - s, 2)})

    # 2) Router (deterministic)
    s = _now_ms()
    path = router_decide_path(correct_answer)
    audit.append({"step": "router", "ms": round(_now_ms() - s, 2), "path": path})

    # 3) Diagnosis agent
    s = _now_ms()
    diag = diagnosis_agent(
        question_text=question_text,
        user_answer=user_answer,
        correct_answer=correct_answer if path == "with_correct_answer" else None,
        memories_text=memories_text,
        language_pref=language_pref,
        lite_mode=lite_mode,
    )
    audit.append({"step": "diagnosis_agent", "ms": round(_now_ms() - s, 2)})

    for k in ["mistake_type", "root_cause", "corrected_reasoning", "one_example", "memory_unit"]:
        if k not in diag:
            raise RuntimeError(f"Diagnosis agent missing key: {k}")

    mistake_type = str(diag["mistake_type"])
    root_cause = str(diag["root_cause"])
    corrected_reasoning = str(diag["corrected_reasoning"])
    one_example = str(diag["one_example"])
    mu = diag.get("memory_unit") or {}
    summary = str(mu.get("summary", "") or "")
    metadata = mu.get("metadata", {})
    if not isinstance(metadata, dict):
        metadata = {}

    # 4) Tutor agent
    s = _now_ms()
    tutor = tutor_agent(
        question_text=question_text,
        corrected_reasoning=corrected_reasoning,
        mistake_type=mistake_type,
        language_pref=language_pref,
        lite_mode=lite_mode,
    )
    audit.append({"step": "tutor_agent", "ms": round(_now_ms() - s, 2)})

    # 5) Stable pattern key (derived in code)
    s = _now_ms()
    pattern_key = derive_pattern_key(mistake_type=mistake_type, root_cause=root_cause)
    audit.append({"step": "derive_pattern_key", "ms": round(_now_ms() - s, 2), "pattern_key": pattern_key})

    # 6) Write Attempt
    s = _now_ms()
    attempt = Attempt(
        user_id=user_id,
        question_text=question_text,
        user_answer=user_answer,
        correct_answer=correct_answer,
        diagnosis=corrected_reasoning,
        mistake_type=mistake_type,
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    audit.append({"step": "db_write_attempt", "ms": round(_now_ms() - s, 2)})

    # 7) Upsert MemoryUnit
    s = _now_ms()
    memory_row = upsert_memory_unit(
        db=db,
        user_id=user_id,
        pattern_key=pattern_key,
        summary=summary,
        metadata=metadata,
    )
    audit.append({"step": "db_upsert_memory", "ms": round(_now_ms() - s, 2), "frequency": int(memory_row.frequency or 1)})

    # 8) Optional drill agent
    drill = None
    if include_drill:
        s = _now_ms()
        drill = build_drill_from_pattern(
            pattern_key=pattern_key,
            pattern_summary=summary or root_cause,
            language_pref=language_pref,
            lite_mode=lite_mode,
        )
        audit.append({"step": "drill_agent", "ms": round(_now_ms() - s, 2)})

    audit.append({"step": "total", "ms": round(_now_ms() - t0, 2)})

    return (
        {
            "path": path,
            "mistake_type": mistake_type,
            "root_cause": root_cause,
            "corrected_reasoning": corrected_reasoning,
            "one_example": one_example,
            "minimal_fix": str(tutor.get("minimal_fix", "")),
            "checklist": tutor.get("checklist", []),
            "pattern_key": pattern_key,
            "pattern_frequency": int(memory_row.frequency or 1),
            "memory_unit_id": str(memory_row.id),
            "attempt_id": str(attempt.id),
            "drill": drill,
            "audit": audit,  # ✅ NEW
        },
        attempt,
        memory_row,
    )
