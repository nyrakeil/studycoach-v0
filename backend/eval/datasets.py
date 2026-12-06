# Owner: B (P), A (S)
"""
Dataset loading and validation (BLUEPRINT §11, eval/datasets/README.md).

Every item needs `id` and `split: dev|test`; ids are unique. `review_status: draft` datasets can
only be run on `dev` unless allow_draft is set (and then every result is marked draft).
Item fields are checked per dataset type so a broken file fails before any LLM call.

Grading labels may come from blind label sheets (S-043): the dataset lists `label_sheets:` (paths
relative to the dataset file), each sheet names one `annotator` and holds `{id, label}` per item, so
annotators label independently without seeing each other's labels. Unlabelled items are allowed only
while `review_status: draft`; they have no gold label and are left out of accuracy metrics.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

VERDICTS = ("correct", "partially_correct", "incorrect")
REQUIRED: dict[str, tuple[str, ...]] = {
    "retrieval": ("question", "gold"),
    "qa": ("question", "in_scope"),
    "grading": ("question", "expected_answer", "rubric", "answer", "labels"),
}


class DatasetError(ValueError):
    pass


@dataclass
class Dataset:
    kind: str
    course_id: str
    review_status: str
    items: list[dict[str, Any]]
    sha256: str
    path: str
    documents: list[dict[str, Any]] = field(default_factory=list)
    verification: str = ""  # free text, e.g. "Claude-drafted, not human-verified"; copied into results

    def split(self, name: str) -> list[dict[str, Any]]:
        return [i for i in self.items if i["split"] == name]


def _check_item(kind: str, item: dict, doc_keys: set[str], draft: bool = False) -> None:
    iid = item.get("id", "?")
    missing = [f for f in REQUIRED[kind] if item.get(f) in (None, "", [])]
    if missing:
        raise DatasetError(f"{iid}: missing {missing}")
    if item.get("split") not in ("dev", "test"):
        raise DatasetError(f"{iid}: split must be dev or test")
    if kind == "retrieval":
        for g in item["gold"]:
            if g.get("doc_key") not in doc_keys or not g.get("pages"):
                raise DatasetError(f"{iid}: gold needs a known doc_key and pages")
    if kind == "qa":
        if not isinstance(item["in_scope"], bool):
            raise DatasetError(f"{iid}: in_scope must be true/false")
        if item["in_scope"] and not item.get("reference_answer"):
            raise DatasetError(f"{iid}: in-scope items need reference_answer")
    if kind == "grading":
        if not isinstance(item["rubric"], list):
            raise DatasetError(f"{iid}: rubric must be a list")
        labels = item["labels"]
        if not isinstance(labels, dict) or (not labels and not draft):
            raise DatasetError(f"{iid}: labels must map annotator -> verdict (empty only while draft)")
        for who, v in labels.items():
            if v not in VERDICTS:
                raise DatasetError(f"{iid}: label {who}={v!r} not in {VERDICTS}")
        if item.get("gold") is not None and item["gold"] not in VERDICTS:
            raise DatasetError(f"{iid}: gold must be one of {VERDICTS}")


def load(path: str | Path) -> Dataset:
    p = Path(path)
    raw = p.read_bytes()
    data = yaml.safe_load(raw) or {}
    kind = data.get("dataset")
    if kind not in REQUIRED:
        raise DatasetError(f"{p.name}: dataset must be one of {list(REQUIRED)}")
    items = data.get("items") or []
    if not items:
        raise DatasetError(f"{p.name}: no items")
    docs = data.get("documents") or []
    doc_keys = {d.get("doc_key") for d in docs}
    ids = [i.get("id") for i in items]
    if len(set(ids)) != len(ids) or None in ids:
        raise DatasetError(f"{p.name}: item ids must be present and unique")
    if kind == "grading":
        for sheet in data.get("label_sheets") or []:
            _merge_label_sheet(p.parent / sheet, items)
    draft = data.get("review_status", "draft") == "draft"
    for item in items:
        _check_item(kind, item, doc_keys, draft)
    return Dataset(kind=kind, course_id=data.get("course_id", "llm"),
                   review_status=data.get("review_status", "draft"), items=items,
                   sha256=hashlib.sha256(raw).hexdigest(), path=str(p), documents=docs,
                   verification=str(data.get("verification") or ""))


def _merge_label_sheet(path: Path, items: list[dict]) -> None:
    """Copy one annotator's blind labels into item["labels"]. A sheet whose answer text no longer
    matches the dataset is refused (the annotator labelled something else)."""
    try:
        sheet = yaml.safe_load(path.read_bytes()) or {}
    except OSError as e:
        raise DatasetError(f"label sheet {path.name}: {e}") from e
    who = sheet.get("annotator")
    if not who or not isinstance(who, str):
        raise DatasetError(f"label sheet {path.name}: needs an annotator")
    by_id = {i.get("id"): i for i in items}
    for row in sheet.get("items") or []:
        iid, label = row.get("id"), row.get("label")
        if iid not in by_id:
            raise DatasetError(f"label sheet {path.name}: unknown item {iid}")
        item = by_id[iid]
        if "answer" in row and row["answer"] != item.get("answer"):
            raise DatasetError(f"label sheet {path.name}: {iid} answer differs from the dataset")
        if label in (None, ""):
            continue
        if label not in VERDICTS:
            raise DatasetError(f"label sheet {path.name}: {iid} label {label!r} not in {VERDICTS}")
        # own copy: YAML aliases can make several items share one labels mapping
        labels = item["labels"] = dict(item.get("labels") or {})
        if labels.get(who) not in (None, label):
            raise DatasetError(f"{iid}: {who} labelled both inline and in {path.name}, differently")
        labels[who] = label


def gold_label(item: dict) -> str | None:
    """Adjudicated `gold` if present; else the label when all annotators agree; else None (needs adjudication)."""
    if item.get("gold"):
        return item["gold"]
    labels = set(item["labels"].values())
    return labels.pop() if len(labels) == 1 else None

# ---- A section (secondary owner; INTEGRATION_PLAN §6.2, D-037/D-048) ---------------------------
# A's dataset kinds (diagnosis, recurrence, policy) are validated like B's: required fields per item,
# dev/test split, unique ids, and draft datasets refused on `test` by the harness.
from eval import runners_a as _runners_a  # noqa: E402

REQUIRED.update(_runners_a.A_REQUIRED)
# ---- end A section --------------------------------------------------------------------------------
