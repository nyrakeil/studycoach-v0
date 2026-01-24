import uuid
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.models import MemoryUnit
from app.services.claude_json import call_claude_json


def build_drill_from_pattern(
    *,
    pattern_key: str,
    pattern_summary: str,
    language_pref: Optional[str] = None,
    lite_mode: bool = False,
) -> Dict[str, Any]:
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

    style_rules = "Be concise." if lite_mode else "Be clear and student-friendly."

    prompt = (
        f"Return ONLY JSON matching this schema:\n{required_schema}\n\n"
        f"STYLE: {style_rules}\n"
        f"LANGUAGE_PREFERENCE: {language_pref or 'english'}\n\n"
        f"PATTERN_KEY: {pattern_key}\n"
        f"PATTERN_SUMMARY: {pattern_summary}\n\n"
        "Create 2 micro-questions that directly target this mistake.\n"
        "Include a short rubric for what earns full credit.\n"
    )

    data = call_claude_json(system=system, prompt=prompt, max_tokens=600, temperature=0.2)

    # Minimal validation + deterministic fallback
    if not isinstance(data, dict) or "drill" not in data:
        return {
            "pattern_key": pattern_key,
            "drill": {
                "q1": {
                    "question": f"Quick check: Explain the correct approach for pattern '{pattern_key}'.",
                    "expected_answer": "A clear correct approach (steps) that avoids the mistake.",
                    "rubric": "Must include the key rule + one example.",
                },
                "q2": {
                    "question": "Do a similar example and show the correct final answer.",
                    "expected_answer": "Correct final answer with minimal correct reasoning.",
                    "rubric": "Correct result + no contradiction in steps.",
                },
            },
            "tips": ["We could not generate an AI drill; using fallback drill."],
        }

    return data


def fetch_memory_unit(
    db: Session,
    *,
    user_id: uuid.UUID,
    memory_unit_id: Optional[str] = None,
    pattern_key: Optional[str] = None,
) -> Optional[MemoryUnit]:
    q = db.query(MemoryUnit).filter(MemoryUnit.user_id == user_id)

    if memory_unit_id:
        try:
            mu_uuid = uuid.UUID(memory_unit_id)
        except Exception:
            return None
        return q.filter(MemoryUnit.id == mu_uuid).first()

    if pattern_key:
        return q.filter(MemoryUnit.pattern_key == pattern_key).first()

    return None
