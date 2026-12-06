# Owner: B (P), A (S)
"""Evaluation configurations (BLUEPRINT §11). Same model, parameters, data and documents for all."""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class EvalConfig:
    name: str
    retrieval: bool
    memory: bool
    taxonomy: bool
    orchestration: bool
    description: str

    def as_dict(self) -> dict:
        return asdict(self)


CONFIGS: dict[str, EvalConfig] = {c.name: c for c in [
    EvalConfig("C0", False, False, False, False, "Standalone LLM (single prompt)"),
    EvalConfig("C1", True, False, False, False, "RAG baseline (retrieve then answer)"),
    EvalConfig("C2", True, True, True, True, "Full StudyCoach"),
    EvalConfig("A1", True, False, True, True, "C2 without persistent memory"),
    EvalConfig("A2", True, True, False, True, "C2 without stable taxonomy (free-text labels, like v0)"),
    EvalConfig("A3", True, True, True, False, "C2 without conditional orchestration (always explain + assess)"),
    EvalConfig("A4", False, True, True, True, "C2 without retrieval"),
]}


def parse_configs(text: str) -> list[EvalConfig]:
    names = [n.strip().upper() for n in text.split(",") if n.strip()]
    unknown = [n for n in names if n not in CONFIGS]
    if unknown:
        raise ValueError(f"unknown config(s) {unknown}; known: {list(CONFIGS)}")
    return [CONFIGS[n] for n in names]
