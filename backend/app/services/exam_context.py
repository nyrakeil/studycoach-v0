# backend/app/services/exam_context.py

from __future__ import annotations

from typing import Optional


ALLOWED_EXAM_CONTEXTS = {"none", "general", "jee", "neet", "bitsat", "keam"}


def normalize_exam_context(exam_context: Optional[str]) -> str:
    ctx = (exam_context or "").strip().lower()
    if not ctx:
        return "none"
    if ctx not in ALLOWED_EXAM_CONTEXTS:
        return "general"
    return ctx


def exam_style_instructions(exam_context: str) -> str:
    """
    Light exam flavor ONLY. No long coaching. No syllabus claims.
    """
    ctx = normalize_exam_context(exam_context)

    if ctx == "jee":
        return (
            "EXAM_STYLE (JEE light): crisp, no fluff, focus on common traps, "
            "optionally phrase one drill as MCQ-style and one as integer-type."
        )
    if ctx == "neet":
        return (
            "EXAM_STYLE (NEET light): clarity + typical traps, keep steps minimal, "
            "avoid advanced assumptions; one drill can be assertion-reason style."
        )
    if ctx == "bitsat":
        return (
            "EXAM_STYLE (BITSAT light): speed-focused, shortcut mindset, "
            "one drill can be time-pressure friendly."
        )
    if ctx == "keam":
        return (
            "EXAM_STYLE (KEAM light): clean fundamentals + accuracy; "
            "highlight one common trap in 1 line."
        )
    if ctx == "general":
        return (
            "EXAM_STYLE (India exam light): highlight common trap patterns briefly; "
            "keep output structured."
        )
    return "EXAM_STYLE: none"


def exam_trap_hint(
    *,
    exam_context: str,
    pattern_key: str,
    mistake_type: str,
    root_cause: str,
) -> Optional[str]:
    """
    Deterministic, judge-friendly “India exam trap” line.
    Keeps claims conservative: “common trap”, not “guaranteed”.
    """
    ctx = normalize_exam_context(exam_context)
    if ctx in {"none"}:
        return None

    pk = (pattern_key or "").strip().lower()
    mt = (mistake_type or "").strip().lower()
    rc = (root_cause or "").strip().lower()

    # Small deterministic mapping (expand later if you want)
    if "inverse" in pk or "inverse" in mt or "inverse" in rc:
        return "Exam trap: students often repeat the same operation instead of using the inverse to isolate the variable."

    if "sign" in pk or "negative" in rc or "minus" in rc:
        return "Exam trap: sign errors (missing a minus, flipping inequality, wrong transposition) are one of the most common time-killers."

    if "unit" in pk or "units" in rc or "conversion" in rc:
        return "Exam trap: unit mismatches (cm↔m, g↔kg, ml↔L) silently break otherwise-correct reasoning."

    if "percentage" in pk or "percent" in rc:
        return "Exam trap: % problems fail when students forget ‘percent means /100’ or mix up base quantity."

    if "ratio" in pk or "proportion" in rc:
        return "Exam trap: ratio/proportion mistakes happen when you cross-multiply the wrong pairs or assume linearity without checking."

    if "formula" in pk or "memor" in rc:
        return "Exam trap: wrong formula recall—always verify variable meaning and units before substituting."

    # Default safe line
    return "Exam trap: focus on the exact operation, sign, and what the question is truly asking—most mistakes are tiny but fatal under time pressure."
