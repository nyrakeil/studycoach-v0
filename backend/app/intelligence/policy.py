# Owner: A
"""
Deterministic intervention policy (A-020, D-009). Pure function: same signals,
same intervention. Precedence (top wins), PROJECT_BLUEPRINT §7.1:

  1. LLM / infrastructure failure            -> error
  2. retrieval insufficient                  -> ungrounded
  3. diagnosis low_confidence                -> clarify
  4. diagnosis unclassified (novel)          -> general_feedback
  5. a direct prerequisite is weak           -> prerequisite_remediation
  6. confirmed misconception seen >= 2 times -> targeted_contrast
  7. answer correct and concept mastered     -> advance
  8. default                                 -> explain_and_check

The LLM never chooses the intervention; it only generates content for it.
"""
from __future__ import annotations

from typing import Optional

from app.contracts.orchestration import Intervention, PolicySignals

REPEAT_THRESHOLD = 2  # occurrences of the same confirmed misconception, including now


def _target(signals: PolicySignals) -> Optional[str]:
    if signals.diagnosis is not None and signals.diagnosis.concept_id:
        return signals.diagnosis.concept_id
    if signals.concept_mastery is not None:
        return signals.concept_mastery.concept_id
    return None


def select(signals: PolicySignals) -> Intervention:
    d = signals.diagnosis
    status = d.status if d is not None else None

    if signals.failure:
        return Intervention(type="error", reason="LLM or infrastructure failure", target_concept_id=None)

    if not signals.grounding_sufficient:
        return Intervention(type="ungrounded", reason="course materials do not cover the question",
                            target_concept_id=None)

    if status == "low_confidence":
        return Intervention(type="clarify", reason="diagnosis confidence below threshold",
                            target_concept_id=_target(signals))

    if status == "unclassified":
        return Intervention(type="general_feedback", reason="no matching misconception in the course taxonomy",
                            target_concept_id=_target(signals))

    if signals.weak_prerequisites:
        prereq = signals.weak_prerequisites[0]
        return Intervention(type="prerequisite_remediation",
                            reason=f"weak prerequisite {prereq.concept_id}",
                            target_concept_id=prereq.concept_id)

    if status == "confirmed" and signals.misconception_count >= REPEAT_THRESHOLD:
        return Intervention(type="targeted_contrast",
                            reason=f"misconception seen {signals.misconception_count} times",
                            target_concept_id=_target(signals))

    mastered = signals.concept_mastery is not None and signals.concept_mastery.state == "mastered"
    if signals.answer_correct is True and mastered:
        return Intervention(type="advance", reason="answer correct and concept mastered",
                            target_concept_id=_target(signals))

    if status == "confirmed":
        reason = "first confirmed occurrence"
    elif status == "no_error":
        reason = "no error found; checking understanding"
    else:
        reason = "no diagnosis; explaining the concept"
    return Intervention(type="explain_and_check", reason=reason, target_concept_id=_target(signals))
