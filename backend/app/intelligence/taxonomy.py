# Owner: A
"""
Course misconception taxonomy (A-010; DB-backed candidates/validate arrive in A-016).

Source of truth: backend/data/taxonomy/<course>/misconceptions.yaml (human-reviewed).
`check_misconceptions` is pure, so B's loader (scripts/load_taxonomy.py, B-010)
can reuse it before upserting rows. LLM-generated labels never enter this file
automatically (D-015).
"""
from __future__ import annotations

import pathlib
from typing import Any, Iterable, Optional

import yaml

from app.contracts.common import is_child_id, is_course_id, is_taxonomy_id
from app.contracts.diagnosis import MisconceptionRef

TAXONOMY_DIR = pathlib.Path(__file__).resolve().parents[2] / "data" / "taxonomy"
REQUIRED_FIELDS = ("id", "concept_id", "name", "description", "correct", "status")
STATUSES = ("active", "deprecated")


def taxonomy_path(course_id: str, kind: str) -> pathlib.Path:
    if not is_course_id(course_id):
        raise ValueError(f"invalid course_id {course_id!r}")
    return TAXONOMY_DIR / course_id / f"{kind}.yaml"


def read_yaml(path: pathlib.Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)  # safe_load: no arbitrary object construction
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: top level must be a mapping")
    return data


def check_misconceptions(data: dict[str, Any], *, concept_ids: Optional[Iterable[str]] = None) -> list[str]:
    """Return a list of problems (empty = valid). `concept_ids`: known concept IDs to check references."""
    errors: list[str] = []
    course_id = data.get("course_id")
    if not isinstance(course_id, str) or not is_course_id(course_id):
        return [f"invalid course_id {course_id!r}"]
    items = data.get("misconceptions")
    if not isinstance(items, list) or not items:
        return ["misconceptions must be a non-empty list"]
    known = set(concept_ids) if concept_ids is not None else None
    seen: set[str] = set()
    for i, m in enumerate(items):
        where = f"misconceptions[{i}]"
        if not isinstance(m, dict):
            errors.append(f"{where}: must be a mapping")
            continue
        missing = [f for f in REQUIRED_FIELDS if not isinstance(m.get(f), str) or not m[f].strip()]
        if missing:
            errors.append(f"{where}: missing or empty {', '.join(missing)}")
            continue
        extra = set(m) - set(REQUIRED_FIELDS)
        if extra:
            errors.append(f"{where} {m['id']}: unknown fields {sorted(extra)}")
        mid, cid = m["id"], m["concept_id"]
        if not is_taxonomy_id(mid):
            errors.append(f"{where}: malformed id {mid!r}")
        if not is_child_id(cid, course_id):
            errors.append(f"{where} {mid}: concept_id {cid!r} is not a concept of course {course_id!r}")
        if not is_child_id(mid, cid):
            errors.append(f"{where}: id {mid!r} must be <concept_id>.<slug> under {cid!r}")
        if mid in seen:
            errors.append(f"{where}: duplicate id {mid!r}")
        seen.add(mid)
        if m["status"] not in STATUSES:
            errors.append(f"{where} {mid}: status must be one of {STATUSES}")
        if known is not None and cid not in known:
            errors.append(f"{where} {mid}: unknown concept_id {cid!r}")
    return errors


def load_misconceptions(course_id: str, *, include_deprecated: bool = False) -> list[MisconceptionRef]:
    """Load and validate the course file. Raises ValueError listing every problem."""
    data = read_yaml(taxonomy_path(course_id, "misconceptions"))
    if data.get("course_id") != course_id:
        raise ValueError(f"file course_id {data.get('course_id')!r} != {course_id!r}")
    concepts_file = taxonomy_path(course_id, "concepts")
    concept_ids = None
    if concepts_file.exists():  # B-002; until then only the format is checked
        concepts = read_yaml(concepts_file).get("concepts") or []
        concept_ids = [c.get("id") for c in concepts if isinstance(c, dict)]
    errors = check_misconceptions(data, concept_ids=concept_ids)
    if errors:
        raise ValueError("invalid misconception taxonomy:\n  " + "\n  ".join(errors))
    return [
        MisconceptionRef(misconception_id=m["id"], concept_id=m["concept_id"], name=m["name"],
                         description=m["description"])
        for m in data["misconceptions"]
        if include_deprecated or m["status"] == "active"
    ]


# ---- §4.5 interface (YAML-backed until migration 0003 / A-015 adds the DB tables) ----

_CACHE: dict[str, list[MisconceptionRef]] = {}


def course_misconceptions(course_id: str) -> list[MisconceptionRef]:
    """Active misconceptions for a course, loaded once per process from the reviewed YAML."""
    if course_id not in _CACHE:
        try:
            _CACHE[course_id] = load_misconceptions(course_id)
        except FileNotFoundError:
            return []  # unknown course: not cached, so request-supplied IDs can't grow the cache
    return _CACHE[course_id]


def candidates(db: Any, *, course_id: str, concept_ids: list[str]) -> list[MisconceptionRef]:
    """Misconceptions of `course_id`, optionally narrowed to `concept_ids` (empty = all).
    `db` is unused until the taxonomy lives in the database (A-015/B-010)."""
    if not is_course_id(course_id):
        return []
    items = course_misconceptions(course_id)
    if concept_ids:
        wanted = set(concept_ids)
        items = [m for m in items if m.concept_id in wanted]
    return list(items)


def validate(db: Any, *, concept_id: str, misconception_id: Optional[str]) -> bool:
    """True if the IDs exist in the reviewed taxonomy and belong together (same course)."""
    if not is_taxonomy_id(concept_id):
        return False
    course = concept_id.split(".", 1)[0]
    items = course_misconceptions(course)
    if misconception_id is None:
        return any(m.concept_id == concept_id for m in items)
    return any(m.misconception_id == misconception_id and m.concept_id == concept_id for m in items)


def correct_view(misconception_id: str) -> Optional[str]:
    """The reviewed 'correct' text for a misconception (used for targeted contrast)."""
    if not is_taxonomy_id(misconception_id):
        return None
    data = read_yaml(taxonomy_path(misconception_id.split(".", 1)[0], "misconceptions"))
    for m in data.get("misconceptions") or []:
        if isinstance(m, dict) and m.get("id") == misconception_id:
            return m.get("correct")
    return None
