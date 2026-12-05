# backend/app/services/drill_service.py

import logging
import uuid
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.models import MemoryUnit
from app.services.claude_json import ClaudeResponseError, call_claude_json
from app.services.memory_service import exclude_fallback_rows
from app.services.exam_context import normalize_exam_context, exam_style_instructions

logger = logging.getLogger(__name__)


def build_drill_from_pattern(
    *,
    pattern_key: str,
    pattern_summary: str,
    language_pref: Optional[str] = None,
    lite_mode: bool = False,
    exam_context: Optional[str] = None,
) -> Dict[str, Any]:
    ctx = normalize_exam_context(exam_context)
    exam_style = exam_style_instructions(ctx)

    system = (
        "You are Study Coach Drill Agent.\n"
        "You MUST output ONLY valid JSON. No markdown, no commentary.\n"
        "Goal: generate a micro-drill to fix ONE recurring mistake pattern.\n"
    )

    required_schema = {
        "pattern_key": "string",
        "drill": {
            "q1": {"question": "string", "expected_answer": "string", "rubric": "string"},
            "q2": {"question": "string", "expected_answer": "string", "rubric": "string"},
        },
        "tips": ["string"],
    }

    # Silent Lite mode = less verbose, more structured
    if lite_mode:
        style_rules = (
            "SILENT_LITE: ultra concise. "
            "No extra explanation. "
            "Each expected_answer <= 2 lines. "
            "tips length <= 2."
        )
        max_tokens = 380
    else:
        style_rules = "Clear and student-friendly."
        max_tokens = 650

    prompt = (
        f"Return ONLY JSON matching this schema:\n{required_schema}\n\n"
        f"STYLE: {style_rules}\n"
        f"LANGUAGE_PREFERENCE: {language_pref or 'english'}\n"
        f"EXAM_CONTEXT: {ctx}\n"
        f"{exam_style}\n\n"
        f"PATTERN_KEY: {pattern_key}\n"
        f"PATTERN_SUMMARY: {pattern_summary}\n\n"
        "Create 2 micro-questions that directly target this mistake.\n"
        "If EXAM_CONTEXT != none: make q1 MCQ-like (include options in the question text), "
        "and q2 integer/numeric-answer style.\n"
        "Rubric must be short: what earns full credit.\n"
    )

    try:
        data = call_claude_json(system=system, prompt=prompt, max_tokens=max_tokens, temperature=0.2)
    except ClaudeResponseError as e:
        logger.warning("drill_agent: LLM response unusable (reason=%s); using deterministic fallback", e.reason)
        data = None
    except Exception as e:  # network / API errors: never surface as a 500
        logger.warning("drill_agent: LLM call failed (%s); using deterministic fallback", type(e).__name__)
        data = None

    # Minimal validation + deterministic fallback
    if not isinstance(data, dict) or not isinstance(data.get("drill"), dict):
        return {
            "pattern_key": pattern_key,
            "drill": {
                "q1": {
                    "question": f"[MCQ] Which step fixes '{pattern_key}'?\n(A) Repeat same operation\n(B) Use inverse operation\n(C) Ignore constant\n(D) Guess",
                    "expected_answer": "B",
                    "rubric": "Full credit: chooses inverse-operation fix.",
                },
                "q2": {
                    "question": "Numeric: Solve a similar mini example correctly (show final answer only).",
                    "expected_answer": "Correct final answer.",
                    "rubric": "Full credit: correct final value.",
                },
            },
            "tips": ["Use inverse operations.", "Do the same to both sides."],
        }

    # Enforce silent-lite constraints deterministically (extra safety)
    if lite_mode:
        tips = data.get("tips") or []
        if isinstance(tips, list) and len(tips) > 2:
            data["tips"] = tips[:2]

    return data


def fetch_memory_unit(
    db: Session,
    *,
    user_id: uuid.UUID,
    memory_unit_id: Optional[str] = None,
    pattern_key: Optional[str] = None,
) -> Optional[MemoryUnit]:
    q = exclude_fallback_rows(db.query(MemoryUnit).filter(MemoryUnit.user_id == user_id))

    if memory_unit_id:
        try:
            mu_uuid = uuid.UUID(memory_unit_id)
        except Exception:
            return None
        return q.filter(MemoryUnit.id == mu_uuid).first()

    if pattern_key:
        return q.filter(MemoryUnit.pattern_key == pattern_key).first()

    return None
