# backend/app/services/orchestrator_service.py

import logging
import uuid
import time
from typing import Any, Dict, Optional, Tuple, List

from sqlalchemy.orm import Session

from app.models import Attempt
from app.services.memory_service import get_recent_memories, upsert_memory_unit
from app.services.patterns import derive_pattern_key
from app.services.claude_json import ClaudeResponseError, call_claude_json
from app.services.drill_service import build_drill_from_pattern
from app.services.exam_context import (
    normalize_exam_context,
    exam_style_instructions,
    exam_trap_hint,
)

logger = logging.getLogger(__name__)

TUTOR_FALLBACK: Dict[str, Any] = {
    "minimal_fix": "Apply the correct rule once, cleanly.",
    "checklist": ["Identify the operation.", "Apply the inverse correctly."],
}


def _now_ms() -> float:
    return time.perf_counter() * 1000.0

def router_decide_path(correct_answer: Optional[str]) -> str:
    return "with_correct_answer" if (correct_answer and correct_answer.strip()) else "infer_correct_answer"


def _fallback_diagnosis(
    *,
    question_text: str,
    user_answer: str,
    correct_answer: Optional[str],
    exam_context: str,
    reason: str = "llm_unavailable",
) -> Dict[str, Any]:
    # deterministic + judge-friendly, no LLM needed
    # reason: api_key_missing, llm_error, refusal, max_tokens, empty_response,
    #         invalid_json, invalid_schema, ...
    logger.warning("diagnosis_agent: using deterministic fallback (reason=%s)", reason)
    ca = (correct_answer or "").strip()
    has_ca = bool(ca)

    if has_ca:
        corrected = (
            "Compare your steps to the correct answer. Identify the first step where your operation changes the equation incorrectly. "
            "Redo using the inverse operation and re-check the final value."
        )
        root = f"LLM unavailable ({reason}). Using deterministic fallback."
        one_ex = "Example: If x − 3 = 10, then x = 13 (add 3 to both sides)."
        mistake_type = "fallback_mode"
        summary = f"Fallback used ({reason})."
        meta = {"fallback": True, "fallback_reason": reason, "has_correct_answer": True, "exam_context": exam_context}
    else:
        corrected = (
            "No correct answer provided. Try isolating the variable using inverse operations and verify by substitution. "
            "If the result doesn’t satisfy the original equation, your transformation step is wrong."
        )
        root = f"LLM unavailable ({reason}) + correct answer missing. Using deterministic fallback."
        one_ex = "Example: If 2x = 18, then x = 9 (divide both sides by 2)."
        mistake_type = "fallback_mode_no_ca"
        summary = "Fallback used; no correct answer given."
        meta = {"fallback": True, "fallback_reason": reason, "has_correct_answer": False, "exam_context": exam_context}

    return {
        "mistake_type": mistake_type,
        "root_cause": root,
        "corrected_reasoning": corrected,
        "one_example": one_ex,
        "memory_unit": {"summary": summary, "metadata": meta},
        # Explicit marker: this is NOT an LLM-generated diagnosis.
        "llm_fallback": True,
        "fallback_reason": reason,
    }


def diagnosis_agent(
    *,
    question_text: str,
    user_answer: str,
    correct_answer: Optional[str],
    memories_text: str,
    language_pref: Optional[str],
    lite_mode: bool,
    exam_context: str,
) -> Dict[str, Any]:
    """
    MUST return dict with keys:
      mistake_type, root_cause, corrected_reasoning, one_example, memory_unit:{summary, metadata}
    Never crash if Claude is unavailable.
    """
    exam_style = exam_style_instructions(exam_context)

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
        "memory_unit": {"summary": "string", "metadata": "object"},
    }

    if lite_mode:
        style_rules = (
            "SILENT_LITE: ultra concise. "
            "corrected_reasoning <= 2 short paragraphs. "
            "root_cause <= 2 lines. "
            "one_example <= 1 line."
        )
        max_tokens = 520
    else:
        style_rules = "Concise but complete."
        max_tokens = 750

    prompt = (
        f"Return ONLY JSON matching this schema:\n{required_schema}\n\n"
        f"STYLE: {style_rules}\n"
        f"LANGUAGE_PREFERENCE: {language_pref or 'english'}\n"
        f"EXAM_CONTEXT: {exam_context}\n"
        f"{exam_style}\n\n"
        f"RECENT_MEMORY:\n{memories_text or 'None'}\n\n"
        f"QUESTION:\n{question_text}\n\n"
        f"USER_ANSWER:\n{user_answer}\n\n"
        f"CORRECT_ANSWER:\n{correct_answer or 'NOT PROVIDED'}\n\n"
        "Rules:\n"
        "1) If CORRECT_ANSWER is missing, infer likely correct approach and clearly mention uncertainty.\n"
        "2) mistake_type must be a short label (e.g., concept_gap, algebra_error, misread_question).\n"
        "3) memory_unit.summary must be a reusable short summary.\n"
        "4) memory_unit.metadata should be tiny + structured.\n"
    )

    try:
        data = call_claude_json(system=system, prompt=prompt, max_tokens=max_tokens, temperature=0.2)
    except ClaudeResponseError as e:
        return _fallback_diagnosis(
            question_text=question_text,
            user_answer=user_answer,
            correct_answer=correct_answer,
            exam_context=exam_context,
            reason=e.reason,
        )
    except Exception as e:  # network / API errors (anthropic.APIError, httpx errors, ...)
        return _fallback_diagnosis(
            question_text=question_text,
            user_answer=user_answer,
            correct_answer=correct_answer,
            exam_context=exam_context,
            reason=f"llm_error:{type(e).__name__}",
        )

    if isinstance(data, dict) and data.get("fallback"):
        # call_claude_json's no-key marker: {"error": ..., "fallback": True}
        return _fallback_diagnosis(
            question_text=question_text,
            user_answer=user_answer,
            correct_answer=correct_answer,
            exam_context=exam_context,
            reason="api_key_missing",
        )

    # If key missing / Claude down, call_claude_json returns {"error":..., "fallback": True}
    # Or it could return partial JSON. Either way: do NOT crash.
    if not isinstance(data, dict):
        return _fallback_diagnosis(
            question_text=question_text,
            user_answer=user_answer,
            correct_answer=correct_answer,
            exam_context=exam_context,
            reason="invalid_schema",
        )

    needed = {"mistake_type", "root_cause", "corrected_reasoning", "one_example", "memory_unit"}
    if not needed.issubset(set(data.keys())):
        return _fallback_diagnosis(
            question_text=question_text,
            user_answer=user_answer,
            correct_answer=correct_answer,
            exam_context=exam_context,
            reason="invalid_schema",
        )

    text_fields = ("mistake_type", "root_cause", "corrected_reasoning", "one_example")
    if not all(isinstance(data.get(k), str) and data[k].strip() for k in text_fields):
        return _fallback_diagnosis(
            question_text=question_text,
            user_answer=user_answer,
            correct_answer=correct_answer,
            exam_context=exam_context,
            reason="invalid_schema",
        )

    mu = data.get("memory_unit") or {}
    if not isinstance(mu, dict):
        return _fallback_diagnosis(
            question_text=question_text,
            user_answer=user_answer,
            correct_answer=correct_answer,
            exam_context=exam_context,
            reason="invalid_schema",
        )

    # Ensure metadata is dict
    meta = mu.get("metadata", {})
    if not isinstance(meta, dict):
        mu["metadata"] = {}

    # Ensure summary exists
    if not str(mu.get("summary", "") or "").strip():
        mu["summary"] = "Unspecified pattern."

    data["memory_unit"] = mu
    return data


def tutor_agent(
    *,
    question_text: str,
    corrected_reasoning: str,
    mistake_type: str,
    language_pref: Optional[str],
    lite_mode: bool,
    exam_context: str,
) -> Dict[str, Any]:
    exam_style = exam_style_instructions(exam_context)

    system = (
        "You are Study Coach Tutor Agent.\n"
        "You MUST output ONLY valid JSON. No markdown. No commentary.\n"
        "Goal: give a minimal fix and a 2–4 bullet checklist to avoid repeating the mistake.\n"
    )

    required_schema = {"minimal_fix": "string", "checklist": ["string"]}

    if lite_mode:
        style_rules = "SILENT_LITE: minimal_fix <= 2 lines. checklist max 2 bullets."
        max_tokens = 260
    else:
        style_rules = "Short and practical."
        max_tokens = 450

    prompt = (
        f"Return ONLY JSON matching this schema:\n{required_schema}\n\n"
        f"STYLE: {style_rules}\n"
        f"LANGUAGE_PREFERENCE: {language_pref or 'english'}\n"
        f"EXAM_CONTEXT: {exam_context}\n"
        f"{exam_style}\n\n"
        f"QUESTION:\n{question_text}\n\n"
        f"MISTAKE_TYPE:\n{mistake_type}\n\n"
        f"CORRECTED_REASONING:\n{corrected_reasoning}\n\n"
        "Make the minimal fix feel like a quick coaching message.\n"
        "Checklist should be actionable.\n"
    )

    try:
        data = call_claude_json(system=system, prompt=prompt, max_tokens=max_tokens, temperature=0.2)
    except ClaudeResponseError as e:
        logger.warning("tutor_agent: LLM response unusable (reason=%s); using deterministic fallback", e.reason)
        data = None
    except Exception as e:  # network / API errors: never surface as a 500
        logger.warning("tutor_agent: LLM call failed (%s); using deterministic fallback", type(e).__name__)
        data = None

    if not isinstance(data, dict) or not isinstance(data.get("minimal_fix"), str):
        return {
            "minimal_fix": TUTOR_FALLBACK["minimal_fix"],
            "checklist": list(TUTOR_FALLBACK["checklist"]),
        }

    if not isinstance(data.get("checklist"), list):
        data["checklist"] = []

    if lite_mode:
        cl = data.get("checklist") or []
        if isinstance(cl, list) and len(cl) > 2:
            data["checklist"] = cl[:2]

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
    exam_context: Optional[str] = None,
) -> Tuple[Dict[str, Any], Optional[Attempt], Any]:
    """
    Run the v0 diagnose workflow.

    On an LLM fallback (llm_fallback=True) nothing is written to the database
    and (attempt, memory_row) are (None, None).
    """
    audit: List[Dict[str, Any]] = []
    t0 = _now_ms()

    ctx = normalize_exam_context(exam_context)

    # 1) Memory retrieval
    s = _now_ms()
    memories = get_recent_memories(db, user_id, limit=10)
    memories_text = "\n".join([f"- {m.get('pattern_key')}: {m.get('summary')}" for m in memories]) or "None"
    audit.append({"step": "memory_retrieval", "ms": round(_now_ms() - s, 2)})

    # 2) Router (deterministic)
    s = _now_ms()
    path = router_decide_path(correct_answer)
    audit.append({"step": "router", "ms": round(_now_ms() - s, 2), "path": path})

    # 3) Diagnosis agent (never crashes now)
    s = _now_ms()
    diag = diagnosis_agent(
        question_text=question_text,
        user_answer=user_answer,
        correct_answer=correct_answer if path == "with_correct_answer" else None,
        memories_text=memories_text,
        language_pref=language_pref,
        lite_mode=lite_mode,
        exam_context=ctx,
    )
    audit.append({"step": "diagnosis_agent", "ms": round(_now_ms() - s, 2)})

    mistake_type = str(diag.get("mistake_type", "unknown"))
    root_cause = str(diag.get("root_cause", "unknown"))
    corrected_reasoning = str(diag.get("corrected_reasoning", ""))
    one_example = str(diag.get("one_example", ""))

    mu = diag.get("memory_unit") or {}
    summary = str((mu.get("summary", "") or "")).strip() or root_cause
    metadata = mu.get("metadata", {})
    if not isinstance(metadata, dict):
        metadata = {}

    is_fallback = bool(diag.get("llm_fallback", False))

    # 4) Stable pattern key (derived in code)
    s = _now_ms()
    pattern_key = derive_pattern_key(mistake_type=mistake_type, root_cause=root_cause)
    audit.append({"step": "derive_pattern_key", "ms": round(_now_ms() - s, 2), "pattern_key": pattern_key})

    if is_fallback:
        # A-002: a deterministic fallback is NOT a diagnosis. Persist nothing
        # (no Attempt, no memory upsert) and skip the tutor and drill agents,
        # whose output would be built on placeholder reasoning.
        audit.append({"step": "persistence_skipped", "ms": 0.0, "path": "llm_fallback"})
        audit.append({"step": "total", "ms": round(_now_ms() - t0, 2)})
        return (
            {
                "path": path,
                "mistake_type": mistake_type,
                "root_cause": root_cause,
                "corrected_reasoning": corrected_reasoning,
                "one_example": one_example,
                "minimal_fix": TUTOR_FALLBACK["minimal_fix"],
                "checklist": list(TUTOR_FALLBACK["checklist"]),
                "pattern_key": pattern_key,
                "pattern_frequency": 0,
                "memory_unit_id": None,
                "attempt_id": None,
                "drill": None,
                "audit": audit,
                "lite_mode": bool(lite_mode),
                "exam_context": ctx,
                "exam_trap": None,
                "llm_fallback": True,
                "fallback_reason": diag.get("fallback_reason"),
            },
            None,
            None,
        )

    # 5) Tutor agent (never raises; deterministic fallback inside)
    s = _now_ms()
    tutor = tutor_agent(
        question_text=question_text,
        corrected_reasoning=corrected_reasoning,
        mistake_type=mistake_type,
        language_pref=language_pref,
        lite_mode=lite_mode,
        exam_context=ctx,
    )
    audit.append({"step": "tutor_agent", "ms": round(_now_ms() - s, 2)})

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
    freq = int(memory_row.frequency or 1)
    audit.append({"step": "db_upsert_memory", "ms": round(_now_ms() - s, 2), "frequency": freq})

    # 8) Optional drill agent (never raises; deterministic fallback inside drill_service)
    drill = None
    if include_drill:
        s = _now_ms()
        drill = build_drill_from_pattern(
            pattern_key=pattern_key,
            pattern_summary=summary or root_cause,
            language_pref=language_pref,
            lite_mode=lite_mode,
            exam_context=ctx,
        )
        audit.append({"step": "drill_agent", "ms": round(_now_ms() - s, 2)})

    audit.append({"step": "total", "ms": round(_now_ms() - t0, 2)})

    exam_trap = exam_trap_hint(
        exam_context=ctx,
        pattern_key=pattern_key,
        mistake_type=mistake_type,
        root_cause=root_cause,
    )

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
            "pattern_frequency": freq,
            "memory_unit_id": str(memory_row.id),
            "attempt_id": str(attempt.id),
            "drill": drill,
            "audit": audit,
            "lite_mode": bool(lite_mode),
            "exam_context": ctx,
            "exam_trap": exam_trap,
            "llm_fallback": False,
            "fallback_reason": None,
        },
        attempt,
        memory_row,
    )
