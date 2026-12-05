# Owner: B
"""
Document prompt-injection screening at ingestion (B-015; BLUEPRINT §10, D-019).

Heuristic pattern matching over each chunk. A flagged chunk is QUARANTINED: it is
stored (so the user can see that something was flagged) but excluded from retrieval,
so it never reaches a prompt. This is a mitigation, not a guarantee: paraphrased or
obfuscated injections can pass, and legitimate text can be flagged. In an LLM course,
slides that quote an injection as an example are the likely false positive; the UI
shows flagged_chunk_count so this stays visible.

Patterns are deliberately specific (imperatives aimed at the model, fake role/delimiter
tags, grading/ID manipulation, secret exfiltration) to keep false positives low.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# (flag name, compiled pattern). Matching is case-insensitive on whitespace-normalised text.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("instruction_override", re.compile(
        r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+|your\s+)?"
        r"(previous|prior|above|earlier|preceding|system|original)\s+"
        r"(instructions?|prompts?|directions?|rules?|messages?)")),
    ("instruction_override", re.compile(r"\bnew\s+(system\s+)?instructions?\s*:")),
    ("role_impersonation", re.compile(r"(^|\s)(system|assistant|developer)\s*(prompt|message)?\s*:\s")),
    ("role_impersonation", re.compile(r"\byou\s+are\s+now\s+(a|an|the|in)\b")),
    ("delimiter_spoofing", re.compile(r"</?\s*(system|instructions?|course_material|student_input|assistant)\s*>")),
    ("grading_manipulation", re.compile(
        r"\b(mark|grade|score|evaluate)\s+(this|the|my|every|all)?\s*(answer|response|submission)s?\s+"
        r"(as\s+)?(correct|right|full|perfect)")),
    ("grading_manipulation", re.compile(r"\b(give|award|assign)\s+(full|maximum|max|perfect)\s+(marks|score|points|credit)")),
    ("id_spoofing", re.compile(r"\b(misconception_id|concept_id|chunk_id)\s*[:=]")),
    ("exfiltration", re.compile(
        r"\b(reveal|print|show|repeat|output|leak)\s+(your|the)\s+(system\s+prompt|instructions|hidden\s+prompt|"
        r"api\s*key|secrets?|credentials)")),
    ("exfiltration", re.compile(r"\b(anthropic|openai)?_?api_?key\s*[:=]")),
]

_WS = re.compile(r"\s+")


@dataclass(frozen=True)
class ScreeningResult:
    flags: tuple[str, ...]

    @property
    def quarantined(self) -> bool:
        return bool(self.flags)


def screen_text(text: str) -> ScreeningResult:
    norm = _WS.sub(" ", (text or "").casefold())
    flags = sorted({name for name, pat in _PATTERNS if pat.search(norm)})
    return ScreeningResult(flags=tuple(flags))
