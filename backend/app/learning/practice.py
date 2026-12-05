# Owner: B
"""
practice/next selection (B-025; API_CONTRACTS §3.7). Deterministic; the LLM only writes the item.

Order (first match wins), see D-028:
  1. an open (ungraded) item of the course      -> resume it, no new LLM call
  2. a recurring open misconception (A memory)  -> targeted item on its concept, unless mastered
  3. two consecutive non-correct on a concept   -> remediate its weakest direct prerequisite
  4. a concept in progress (evidence, not mastered) whose direct prerequisites are not weak
  5. the frontier: first concept in topological order that is not mastered and whose direct
     prerequisites are all mastered (a new learner starts at the roots)
  6. everything mastered                         -> advance, no item
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.contracts.assessment import AssessmentPublic, Recommendation
from app.contracts.common import ContractModel
from app.knowledge import graph
from app.learning import assessment, mastery, ports


class PracticeNext(ContractModel):
    recommendation: Recommendation
    assessment: Optional[AssessmentPublic] = None


@dataclass(frozen=True)
class Target:
    type: str                 # remediate | practice_more | advance
    concept_id: Optional[str]
    misconception_id: Optional[str]
    reason: str


def choose_target(db: Session, *, user_id: UUID, course_id: str) -> Target:
    order = [r.concept_id for r in graph.list_concepts(db, course_id)]
    if not order:
        return Target("advance", None, None, "this course has no concepts yet")
    m = mastery.get_mastery(db, user_id=user_id, concept_ids=order)

    for stat in ports.learner_misconceptions(db, user_id=user_id, course_id=course_id):
        if stat.concept_id in m and m[stat.concept_id].state != "mastered":
            return Target("remediate", stat.concept_id, stat.misconception_id,
                          f"recurring misconception on {stat.concept_id} (seen {stat.count}x)")

    in_progress = [c for c in order if m[c].n_observations > 0 and m[c].state != "mastered"]
    for c in in_progress:
        if mastery.consecutive_incorrect(db, user_id=user_id, concept_id=c) >= 2:
            prereqs = [p.concept_id for p in graph.prerequisites(db, c, 1)]
            if prereqs:
                pm = mastery.get_mastery(db, user_id=user_id, concept_ids=prereqs)
                target = min(prereqs, key=lambda p: (pm[p].p_mastery, p))
                return Target("remediate", target, None,
                              f"repeated difficulty with {c}: revisit the prerequisite {target}")
    for c in in_progress:
        if not graph.weak_prerequisites(db, user_id=user_id, concept_id=c):
            return Target("practice_more", c, None, f"continue practising {c}")

    for c in order:
        if m[c].state == "mastered":
            continue
        prereqs = [p.concept_id for p in graph.prerequisites(db, c, 1)]
        pm = mastery.get_mastery(db, user_id=user_id, concept_ids=prereqs)
        if all(pm[p].state == "mastered" for p in prereqs):
            return Target("practice_more", c, None,
                          f"next concept: {c}" if prereqs else f"start with the foundations: {c}")
    if in_progress:  # every remaining concept is blocked by weak prerequisites: work on the weakest
        c = min(in_progress, key=lambda x: (m[x].p_mastery, x))
        return Target("practice_more", c, None, f"continue practising {c}")
    return Target("advance", None, None, "every concept of the course is mastered (estimate)")


def concept_query(db: Session, concept_id: str) -> str:
    c = graph.concept_out(db, concept_id)
    return f"{c.name}. {c.description or ''}".strip() if c else concept_id
