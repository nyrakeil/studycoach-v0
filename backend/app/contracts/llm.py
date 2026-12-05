# Owner: A
"""LLM service contract (API_CONTRACTS §4.2). Implementation: app/llm/client.py (A-011)."""
from __future__ import annotations

from typing import Literal

from app.contracts.common import ContractModel

PromptBlockKind = Literal["instruction", "student_input", "course_material", "context"]

# Kinds whose text is untrusted data: wrapped in delimiter tags, closing tags escaped.
UNTRUSTED_KINDS: frozenset[str] = frozenset({"student_input", "course_material"})


class PromptBlock(ContractModel):
    kind: PromptBlockKind
    label: str  # e.g. "question", "chunk:<uuid>"
    text: str
