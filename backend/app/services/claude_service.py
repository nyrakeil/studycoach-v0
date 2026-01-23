import json
from typing import Any, Dict, Optional, List

from app.config import get_settings


def _safe_json_loads(text: str) -> Dict[str, Any]:
    """
    Claude sometimes wraps JSON in extra text.
    This extracts the first {...} block and parses it.
    """
    text = (text or "").strip()

    # If it's already clean JSON
    if text.startswith("{") and text.endswith("}"):
        return json.loads(text)

    # Try to extract the first JSON object
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start:end + 1])

    raise ValueError(f"Claude did not return valid JSON. Raw: {text[:300]}")


def diagnose_with_claude(
    question_text: str,
    user_answer: str,
    correct_answer: Optional[str],
    memory_context: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Returns a strict JSON dict with:
    mistake_type, root_cause, corrected_reasoning, one_example, memory_unit
    """
    settings = get_settings()

    # Deterministic fallback if key missing (keeps dev unblocked)
    if not settings.anthropic_api_key:
        return {
            "mistake_type": "unknown",
            "root_cause": "ANTHROPIC_API_KEY not set. Using fallback.",
            "corrected_reasoning": "Set ANTHROPIC_API_KEY to enable diagnosis.",
            "one_example": "Example: If asked 2+2, answer 4.",
            "memory_unit": {
                "pattern_key": "setup_missing_anthropic_key",
                "summary": "Anthropic key missing; diagnosis fallback used.",
                "metadata": {"fallback": True},
            },
        }

    # Lazy import so app still runs even if package issues until used
    from anthropic import Anthropic

    client = Anthropic(api_key=settings.anthropic_api_key)

    system = (
        "You are Study Coach. Diagnose the student's answer precisely.\n"
        "You MUST output ONLY valid JSON. No markdown. No commentary.\n"
        "Be concise but correct."
    )

    mem_text = "\n".join(
        [f"- {m.get('pattern_key')}: {m.get('summary')}" for m in memory_context]
    ) or "None"

    user_payload = {
        "question_text": question_text,
        "user_answer": user_answer,
        "correct_answer": correct_answer,
        "recent_memory": mem_text,
        "required_json_schema": {
            "mistake_type": "string",
            "root_cause": "string",
            "corrected_reasoning": "string",
            "one_example": "string",
            "memory_unit": {
                "pattern_key": "string",
                "summary": "string",
                "metadata": "object",
            },
        },
    }

    prompt = (
        "Return ONLY JSON matching required_json_schema.\n"
        "Rules:\n"
        "1) If correct_answer is missing, infer likely correct approach and explain uncertainty.\n"
        "2) mistake_type must be a short label (e.g., 'concept_gap', 'algebra_error', 'misread_question').\n"
        "3) memory_unit.pattern_key should be stable + reusable for future pattern matching.\n"
        "4) Keep corrected_reasoning short but complete.\n"
        "5) one_example should be a similar mini problem with correct solution.\n\n"
        f"INPUT:\n{json.dumps(user_payload, ensure_ascii=False)}"
    )

    # ✅ IMPORTANT: correct argument name is `system` (NOT systemC)
    msg = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=700,
        temperature=0.2,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    )

    # Anthropic SDK returns content blocks
    text = ""
    for block in msg.content:
        if getattr(block, "type", None) == "text":
            text += block.text

    return _safe_json_loads(text)
