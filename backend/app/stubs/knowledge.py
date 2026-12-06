# Owner: B
"""
Stand-ins for B's knowledge interfaces (API_CONTRACTS §4.3, §4.4):
retrieval.retrieve, grounding.validate_citations, graph.list_concepts/
prerequisites/successors/weak_prerequisites/validate_acyclic.

Same signatures and semantics as the real modules; no database, no embeddings,
no network. State is in-memory and per process: call reset() between tests.

  - retrieve() returns a fixed, *sufficient* result with three chunks by default.
    Use set_next_retrieval() (or insufficient()) to drive the ungrounded branch.
  - The concept graph is a fixed subset of backend/data/taxonomy/llm/concepts.yaml
    (same IDs and edges), so it lines up with A's stub misconceptions.
  - weak_prerequisites() reads mastery from stubs.learning, so tests can make a
    prerequisite weak with learning.set_mastery().
"""
from __future__ import annotations

import uuid
from collections import deque
from typing import Any, Optional
from uuid import UUID

from app.contracts.common import ConceptRef
from app.contracts.knowledge import GraphCycleError
from app.contracts.retrieval import Citation, CitationReport, RetrievalResult, RetrievedChunk
from app.stubs import learning as _learning

# ---- sample data -----------------------------------------------------------------

_NS = uuid.UUID("5f0d1c1e-0000-4000-8000-000000000b01")  # fixed namespace -> stable IDs
SAMPLE_DOCUMENT_ID = uuid.uuid5(_NS, "document:lecture-attention")
SAMPLE_FILENAME = "stub-lecture-attention.pdf"

_SAMPLE_TEXTS = [
    (3, "Scaled dot-product attention computes softmax(QK^T / sqrt(d_k)) V. The 1/sqrt(d_k) "
        "factor keeps the variance of the dot products near 1, so the softmax does not saturate "
        "and gradients stay usable."),
    (4, "Without the scaling, large d_k makes dot products grow in magnitude; softmax then puts "
        "almost all weight on one key and its gradient becomes very small."),
    (9, "Sampling temperature divides the logits before the softmax. Higher temperature flattens "
        "the distribution and makes outputs more random, not more accurate."),
]


def _sample_chunks(course_id: str) -> list[RetrievedChunk]:
    out = []
    for i, (page, text) in enumerate(_SAMPLE_TEXTS):
        out.append(RetrievedChunk(
            chunk_id=uuid.uuid5(_NS, f"chunk:{course_id}:{i}"), document_id=SAMPLE_DOCUMENT_ID,
            filename=SAMPLE_FILENAME, page_start=page, page_end=page, text=text,
            score=round(0.78 - 0.07 * i, 2),
        ))
    return out


# concept_id -> (name, direct prerequisite IDs). Subset of concepts.yaml (B-002).
SAMPLE_CONCEPTS: dict[str, tuple[str, list[str]]] = {
    "llm.probability_softmax": ("Probability and softmax", []),
    "llm.tokenization": ("Tokenization", []),
    "llm.embeddings": ("Token embeddings", ["llm.tokenization"]),
    "llm.attention": ("Attention", ["llm.embeddings"]),
    "llm.sdpa": ("Scaled dot-product attention", ["llm.attention", "llm.probability_softmax"]),
    "llm.self_attention": ("Self-attention", ["llm.embeddings", "llm.sdpa"]),
    "llm.language_modeling": ("Language modeling", ["llm.probability_softmax", "llm.tokenization"]),
    "llm.decoding_strategies": ("Decoding strategies", ["llm.language_modeling"]),
    "llm.sampling_temperature": ("Sampling temperature",
                                 ["llm.decoding_strategies", "llm.probability_softmax"]),
}

# ---- retrieval (§4.3) ------------------------------------------------------------

_next_retrieval: Optional[RetrievalResult] = None
retrieve_calls: list[dict[str, Any]] = []


def set_next_retrieval(result: Optional[RetrievalResult]) -> None:
    """Override what retrieve() returns next (None restores the default sufficient result)."""
    global _next_retrieval
    _next_retrieval = result


def insufficient(reason: str = "low_similarity") -> RetrievalResult:
    """Convenience: an ungrounded result ('no_documents' has no chunks)."""
    if reason == "no_documents":
        return RetrievalResult(chunks=[], sufficient=False, reason="no_documents", top_score=None)
    chunks = [c.model_copy(update={"score": 0.3}) for c in _sample_chunks("llm")[:1]]
    return RetrievalResult(chunks=chunks, sufficient=False, reason=reason, top_score=0.3)  # type: ignore[arg-type]


def retrieve(db: Any, *, user_id: UUID, course_id: str, query: str, k: int = 6) -> RetrievalResult:
    retrieve_calls.append({"user_id": user_id, "course_id": course_id, "k": k})
    if _next_retrieval is not None:
        return _next_retrieval
    chunks = _sample_chunks(course_id)[:k]
    return RetrievalResult(chunks=chunks, sufficient=True, reason="ok",
                           top_score=chunks[0].score if chunks else None)


def validate_citations(citations: list[Citation], retrieval: RetrievalResult) -> CitationReport:
    """Real semantics: a citation is valid iff its chunk was retrieved and its quote (if any)
    is a substring of that chunk. grounded = all valid (and >=1), ungrounded = none valid."""
    by_id = {c.chunk_id: c.text for c in retrieval.chunks}
    valid, invalid = [], []
    for c in citations:
        text = by_id.get(c.chunk_id)
        ok = text is not None and (not c.quote or " ".join(c.quote.split()) in " ".join(text.split()))
        (valid if ok else invalid).append(c)
    if valid and not invalid:
        status = "grounded"
    elif valid:
        status = "partially_grounded"
    else:
        status = "ungrounded"
    return CitationReport(status=status, valid=valid, invalid=invalid)


# ---- knowledge graph (§4.4) ------------------------------------------------------

def _ref(concept_id: str) -> ConceptRef:
    return ConceptRef(concept_id=concept_id, name=SAMPLE_CONCEPTS[concept_id][0])


def list_concepts(db: Any, course_id: str) -> list[ConceptRef]:
    return [_ref(c) for c in SAMPLE_CONCEPTS if c.startswith(course_id + ".")]


def prerequisites(db: Any, concept_id: str, depth: int = 1) -> list[ConceptRef]:
    """Prerequisites up to `depth` levels (1 = direct), nearest first, no duplicates."""
    if concept_id not in SAMPLE_CONCEPTS or depth < 1:
        return []
    seen: dict[str, int] = {}
    frontier = deque([(concept_id, 0)])
    while frontier:
        node, d = frontier.popleft()
        if d == depth:
            continue
        for p in SAMPLE_CONCEPTS[node][1]:
            if p not in seen:
                seen[p] = d + 1
                frontier.append((p, d + 1))
    return [_ref(c) for c in sorted(seen, key=lambda c: (seen[c], c))]


def successors(db: Any, concept_id: str) -> list[ConceptRef]:
    """Direct successors (concepts that list `concept_id` as a prerequisite)."""
    return [_ref(c) for c in sorted(SAMPLE_CONCEPTS) if concept_id in SAMPLE_CONCEPTS[c][1]]


def weak_prerequisites(db: Any, *, user_id: UUID, concept_id: str,
                       threshold: float = 0.5) -> list[ConceptRef]:
    """Direct prerequisites with >=1 mastery observation and p_mastery < threshold."""
    direct = [r.concept_id for r in prerequisites(db, concept_id, depth=1)]
    mastery = _learning.get_mastery(db, user_id=user_id, concept_ids=direct)
    return [_ref(c) for c in direct
            if mastery[c].n_observations >= 1 and mastery[c].p_mastery < threshold]


def validate_acyclic(edges: list[tuple[str, str]]) -> None:
    """Edges are (concept_id, prerequisite_id). Raises GraphCycleError(cycle) on a cycle."""
    nodes = {n for e in edges for n in e}
    prereqs: dict[str, set[str]] = {n: set() for n in nodes}
    for c, p in edges:
        if c == p:
            raise GraphCycleError([c, c])
        prereqs[c].add(p)
    # DFS with colours gives the actual cycle for the error message.
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(n: str) -> None:
        state[n] = 1
        stack.append(n)
        for p in sorted(prereqs[n]):
            if state.get(p) == 1:
                raise GraphCycleError(stack[stack.index(p):] + [p])
            if p not in state:
                visit(p)
        stack.pop()
        state[n] = 2

    for n in sorted(nodes):
        if n not in state:
            visit(n)


def reset() -> None:
    global _next_retrieval
    _next_retrieval = None
    retrieve_calls.clear()
