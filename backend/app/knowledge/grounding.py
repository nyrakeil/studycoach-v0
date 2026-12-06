# Owner: B
"""
Grounding: retrieval sufficiency and citation validation (B-014, B-018; BLUEPRINT §8.5, D-012).

Pure functions, no DB and no LLM, so they are cheap to test and reuse in the eval harness.

Sufficiency (provisional thresholds, D-031 #4): grounded if top-1 similarity >= tau1 AND at
least `min_chunks` chunks score >= tau2. tau1/tau2 come from settings and must be calibrated
on the retrieval dev split before results are reported.

Citations: a citation is valid iff its chunk_id is in the retrieval set and its optional
quote occurs in that chunk (after normalising whitespace, case and typographic quotes).
The model only ever cites chunk IDs it was given; anything else is invalid, never "fixed".
"""
from __future__ import annotations

import re
from typing import Literal, Sequence

from app.contracts.retrieval import Citation, CitationReport, RetrievalResult

Reason = Literal["ok", "no_documents", "low_similarity", "too_few_chunks"]

_WS = re.compile(r"\s+")
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def assess_sufficiency(scores: Sequence[float], *, tau1: float, tau2: float,
                       min_chunks: int = 2) -> tuple[bool, Reason]:
    """`scores`: cosine similarities of the retrieved chunks (any order). Empty = no documents."""
    if not scores:
        return False, "no_documents"
    ordered = sorted(scores, reverse=True)
    if ordered[0] < tau1:
        return False, "low_similarity"
    if sum(1 for s in ordered if s >= tau2) < min_chunks:
        return False, "too_few_chunks"
    return True, "ok"


def _norm(text: str) -> str:
    return _WS.sub(" ", (text or "").translate(_QUOTES)).strip().casefold()


def validate_citations(citations: list[Citation], retrieval: RetrievalResult) -> CitationReport:
    """API_CONTRACTS §4.3. grounded = >=1 valid and none invalid; partially_grounded = mixed;
    ungrounded = no valid citation (including an empty list). Duplicates are counted once."""
    chunks = {c.chunk_id: _norm(c.text) for c in retrieval.chunks}
    valid: list[Citation] = []
    invalid: list[Citation] = []
    seen: set[tuple] = set()
    for c in citations:
        key = (c.chunk_id, _norm(c.quote or ""))
        if key in seen:
            continue
        seen.add(key)
        text = chunks.get(c.chunk_id)
        quote = _norm(c.quote or "")
        ok = text is not None and (not quote or quote in text)
        (valid if ok else invalid).append(c)
    if valid and not invalid:
        status = "grounded"
    elif valid:
        status = "partially_grounded"
    else:
        status = "ungrounded"
    return CitationReport(status=status, valid=valid, invalid=invalid)
