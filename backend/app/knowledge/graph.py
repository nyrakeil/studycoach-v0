# Owner: B
"""
Knowledge graph service (B-016; API_CONTRACTS §4.4). Reads the loaded taxonomy
(courses/concepts/concept_prerequisites). Deprecated concepts are never returned.
Edges are (concept_id, prerequisite_id).
"""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts.common import ConceptRef
from app.contracts.knowledge import ConceptOut
from app.db.models_knowledge import Concept, ConceptPrerequisite
from app.knowledge.concepts import topological_order, validate_acyclic  # noqa: F401  (§4.4 re-export)
from app.learning.mastery import get_mastery


def _refs(db: Session, ids: list[str]) -> list[ConceptRef]:
    if not ids:
        return []
    names = dict(db.execute(select(Concept.id, Concept.name).where(Concept.id.in_(ids),
                                                                     Concept.status == "active")).all())
    return [ConceptRef(concept_id=i, name=names[i]) for i in ids if i in names]


def list_concepts(db: Session, course_id: str) -> list[ConceptRef]:
    """Active concepts of a course in topological order (prerequisites first)."""
    rows = db.execute(select(Concept.id, Concept.name).where(Concept.course_id == course_id,
                                                             Concept.status == "active")).all()
    names = dict(rows)
    edges = [(c, p) for c, p in db.execute(
        select(ConceptPrerequisite.concept_id, ConceptPrerequisite.prerequisite_id)
        .where(ConceptPrerequisite.concept_id.in_(list(names)),
               ConceptPrerequisite.prerequisite_id.in_(list(names)))).all()]
    return [ConceptRef(concept_id=c, name=names[c]) for c in topological_order(edges, names)]


def _direct_prereqs(db: Session, concept_ids: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {c: [] for c in concept_ids}
    for c, p in db.execute(select(ConceptPrerequisite.concept_id, ConceptPrerequisite.prerequisite_id)
                           .where(ConceptPrerequisite.concept_id.in_(concept_ids))
                           .order_by(ConceptPrerequisite.prerequisite_id)).all():
        out[c].append(p)
    return out


def prerequisites(db: Session, concept_id: str, depth: int = 1) -> list[ConceptRef]:
    """Prerequisites up to `depth` levels (1 = direct), nearest first, each once."""
    seen: dict[str, int] = {}
    frontier = [concept_id]
    for level in range(1, max(0, depth) + 1):
        nxt = []
        for ps in _direct_prereqs(db, frontier).values():
            for p in ps:
                if p not in seen and p != concept_id:
                    seen[p] = level
                    nxt.append(p)
        if not nxt:
            break
        frontier = nxt
    return _refs(db, sorted(seen, key=lambda c: (seen[c], c)))


def successors(db: Session, concept_id: str) -> list[ConceptRef]:
    ids = db.scalars(select(ConceptPrerequisite.concept_id).where(ConceptPrerequisite.prerequisite_id == concept_id)
                     .order_by(ConceptPrerequisite.concept_id)).all()
    return _refs(db, list(ids))


def weak_prerequisites(db: Session, *, user_id: UUID, concept_id: str, threshold: float = 0.5) -> list[ConceptRef]:
    """Direct prerequisites with >=1 mastery observation and p_mastery < threshold (BLUEPRINT §7 step 10)."""
    direct = [r.concept_id for r in prerequisites(db, concept_id, depth=1)]
    m = get_mastery(db, user_id=user_id, concept_ids=direct)
    weak = [c for c in direct if m[c].n_observations >= 1 and m[c].p_mastery < threshold]
    weak.sort(key=lambda c: (m[c].p_mastery, c))  # weakest first
    return _refs(db, weak)


def concept_out(db: Session, concept_id: str) -> Optional[ConceptOut]:
    c = db.get(Concept, concept_id)
    if c is None or c.status != "active":
        return None
    return ConceptOut(concept_id=c.id, name=c.name, description=c.description,
                      prerequisite_ids=[r.concept_id for r in prerequisites(db, c.id, 1)])
