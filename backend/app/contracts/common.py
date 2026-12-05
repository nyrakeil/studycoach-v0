# Owner: A (P), B (S). B appends only inside the "B section" below.
"""Common types shared by both engines (API_CONTRACTS §4.1)."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

# ---- taxonomy IDs ----------------------------------------------------------
# Course-scoped and namespaced (D-015): course "llm", concept "llm.sdpa",
# misconception "llm.sdpa.scaling_for_efficiency". IDs come only from the
# reviewed YAML files; LLM-generated labels are never promoted automatically.
COURSE_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
TAXONOMY_ID_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9][a-z0-9_]*)+$")

MAX_QUESTION_CHARS = 4000
MAX_ANSWER_CHARS = 4000


def is_course_id(value: str) -> bool:
    return bool(COURSE_ID_RE.match(value or ""))


def is_taxonomy_id(value: str) -> bool:
    return bool(TAXONOMY_ID_RE.match(value or ""))


def is_child_id(child: str, parent: str) -> bool:
    """True if `child` is directly namespaced under `parent` (one extra segment)."""
    if not (is_taxonomy_id(child) and (is_taxonomy_id(parent) or is_course_id(parent))):
        return False
    prefix = parent + "."
    return child.startswith(prefix) and "." not in child[len(prefix):]


def course_of(taxonomy_id: str) -> str:
    return taxonomy_id.split(".", 1)[0]


# ---- errors ---------------------------------------------------------------

LLMErrorKind = Literal["unavailable", "rate_limited", "refusal", "truncated", "invalid_output"]


class LLMError(Exception):
    """Raised by the LLM service (A) for every unusable call. Never persisted as evidence."""

    def __init__(self, kind: LLMErrorKind, message: str = ""):
        super().__init__(message or kind)
        self.kind: LLMErrorKind = kind


# ---- shared models ----------------------------------------------------------

class ContractModel(BaseModel):
    """Base for contract models: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")


class ConceptRef(ContractModel):
    concept_id: str
    name: str


DiagnosisStatus = Literal["confirmed", "low_confidence", "unclassified", "no_error"]

# ---- B section (B may append below) -----------------------------------------
