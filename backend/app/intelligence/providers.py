# Owner: A
"""
Seams to Developer B's engine, through the API_CONTRACTS §4 interfaces only.

B's modules (app.knowledge.graph, app.learning.mastery) are imported lazily so
the intelligence engine works, and is honest about it, before they exist:
`course_mastery` returns None ("not available") rather than inventing values.
Only a missing B module is tolerated; any other import error propagates.
"""
from __future__ import annotations

import importlib
import logging
from typing import Any, Optional
from uuid import UUID

from app.contracts.mastery import MasteryEstimate

logger = logging.getLogger(__name__)

B_GRAPH = "app.knowledge.graph"
B_MASTERY = "app.learning.mastery"


def _optional_module(name: str) -> Optional[Any]:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as e:
        if e.name and (name == e.name or name.startswith(e.name + ".")):
            return None
        raise


def course_mastery(db: Any, *, user_id: UUID, course_id: str) -> Optional[list[MasteryEstimate]]:
    """Mastery for every concept of the course, in graph order; None if B's engine is absent."""
    graph, mastery = _optional_module(B_GRAPH), _optional_module(B_MASTERY)
    if graph is None or mastery is None:
        logger.info("providers: mastery engine not available")
        return None
    concepts = graph.list_concepts(db, course_id)
    estimates = mastery.get_mastery(db, user_id=user_id, concept_ids=[c.concept_id for c in concepts])
    return [estimates[c.concept_id] for c in concepts if c.concept_id in estimates]
