# Owner: B
"""
Course concept taxonomy and prerequisite graph checks (B-002).

Source of truth: backend/data/taxonomy/<course>/concepts.yaml (human-reviewed).
Everything here is pure (no DB), so the loader (scripts/load_taxonomy.py, B-010),
the graph service and tests share one implementation. Edges are
(concept_id, prerequisite_id): "prerequisite_id must be learned before concept_id".
"""
from __future__ import annotations

import pathlib
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Iterable

import yaml

from app.contracts.common import is_child_id, is_course_id, is_taxonomy_id
from app.contracts.knowledge import GraphCycleError

TAXONOMY_DIR = pathlib.Path(__file__).resolve().parents[2] / "data" / "taxonomy"
REQUIRED_FIELDS = ("id", "name", "description", "prerequisites", "status")
STATUSES = ("active", "deprecated")

Edge = tuple[str, str]  # (concept_id, prerequisite_id)


@dataclass(frozen=True)
class Concept:
    id: str
    course_id: str
    name: str
    description: str
    prerequisites: tuple[str, ...] = field(default_factory=tuple)
    status: str = "active"


@dataclass(frozen=True)
class CourseTaxonomy:
    course_id: str
    title: str
    version: int
    review_status: str
    concepts: tuple[Concept, ...]

    @property
    def edges(self) -> list[Edge]:
        return [(c.id, p) for c in self.concepts for p in c.prerequisites]

    @property
    def ids(self) -> list[str]:
        return [c.id for c in self.concepts]


# ---- graph algorithms ---------------------------------------------------------------

def _find_cycle(nodes: Iterable[str], edges: list[Edge]) -> list[str]:
    """Return one cycle (first node repeated at the end) among `nodes`."""
    prereqs: dict[str, list[str]] = {}
    for c, p in edges:
        prereqs.setdefault(c, []).append(p)
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(n: str) -> list[str] | None:
        state[n] = 1
        stack.append(n)
        for p in sorted(prereqs.get(n, [])):
            if state.get(p) == 1:
                return stack[stack.index(p):] + [p]
            if p not in state:
                found = visit(p)
                if found:
                    return found
        stack.pop()
        state[n] = 2
        return None

    for n in sorted(nodes):
        if n not in state:
            found = visit(n)
            if found:
                return found
    return []  # pragma: no cover - only called when Kahn found leftovers


def topological_order(edges: list[Edge], nodes: Iterable[str] = ()) -> list[str]:
    """Kahn's algorithm: prerequisites first; ties broken alphabetically (deterministic).
    Raises GraphCycleError with the offending cycle (a self-edge is a cycle of length 1)."""
    all_nodes = set(nodes) | {n for e in edges for n in e}
    for c, p in edges:
        if c == p:
            raise GraphCycleError([c, c])
    indegree = {n: 0 for n in all_nodes}          # number of unmet prerequisites
    dependents: dict[str, list[str]] = {n: [] for n in all_nodes}
    for c, p in set(edges):
        indegree[c] += 1
        dependents[p].append(c)
    ready = deque(sorted(n for n, d in indegree.items() if d == 0))
    order: list[str] = []
    while ready:
        n = ready.popleft()
        order.append(n)
        newly = []
        for d in dependents[n]:
            indegree[d] -= 1
            if indegree[d] == 0:
                newly.append(d)
        ready.extend(sorted(newly))
        ready = deque(sorted(ready))
    if len(order) != len(all_nodes):
        leftover = all_nodes - set(order)
        raise GraphCycleError(_find_cycle(leftover, [e for e in edges if e[0] in leftover and e[1] in leftover]))
    return order


def validate_acyclic(edges: list[tuple[str, str]]) -> None:
    """API_CONTRACTS §4.4. Raises GraphCycleError(cycle)."""
    topological_order(edges)


# ---- file checks --------------------------------------------------------------------

def taxonomy_path(course_id: str, kind: str = "concepts") -> pathlib.Path:
    if not is_course_id(course_id):
        raise ValueError(f"invalid course_id {course_id!r}")
    return TAXONOMY_DIR / course_id / f"{kind}.yaml"


def read_yaml(path: pathlib.Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)  # safe_load: no arbitrary object construction
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: top level must be a mapping")
    return data


def check_concepts(data: dict[str, Any]) -> list[str]:
    """Return every problem in a parsed concepts.yaml (empty list = valid)."""
    errors: list[str] = []
    course_id = data.get("course_id")
    if not isinstance(course_id, str) or not is_course_id(course_id):
        return [f"invalid course_id {course_id!r}"]
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        errors.append("title must be a non-empty string")
    items = data.get("concepts")
    if not isinstance(items, list) or not items:
        return errors + ["concepts must be a non-empty list"]

    seen: dict[str, str] = {}
    edges: list[Edge] = []
    for i, c in enumerate(items):
        where = f"concepts[{i}]"
        if not isinstance(c, dict):
            errors.append(f"{where}: must be a mapping")
            continue
        missing = [f for f in REQUIRED_FIELDS if f not in c]
        if missing:
            errors.append(f"{where}: missing {', '.join(missing)}")
            continue
        extra = set(c) - set(REQUIRED_FIELDS)
        cid = c["id"]
        if extra:
            errors.append(f"{where} {cid}: unknown fields {sorted(extra)}")
        for f in ("id", "name", "description", "status"):
            if not isinstance(c[f], str) or not c[f].strip():
                errors.append(f"{where}: {f} must be a non-empty string")
        if not isinstance(cid, str):
            continue
        if not is_taxonomy_id(cid) or not is_child_id(cid, course_id):
            errors.append(f"{where}: id {cid!r} must be {course_id}.<slug>")
        if cid in seen:
            errors.append(f"{where}: duplicate id {cid!r}")
        seen[cid] = c.get("status", "")
        if c["status"] not in STATUSES:
            errors.append(f"{where} {cid}: status must be one of {STATUSES}")
        prereqs = c["prerequisites"]
        if not isinstance(prereqs, list) or not all(isinstance(p, str) for p in prereqs):
            errors.append(f"{where} {cid}: prerequisites must be a list of concept IDs")
            continue
        if len(set(prereqs)) != len(prereqs):
            errors.append(f"{where} {cid}: duplicate prerequisites")
        edges.extend((cid, p) for p in prereqs)

    for c, p in edges:
        if p not in seen:
            errors.append(f"{c}: unknown prerequisite {p!r}")
        elif seen.get(c) == "active" and seen[p] == "deprecated":
            errors.append(f"{c}: active concept depends on deprecated {p!r}")
    if not errors:
        try:
            topological_order(edges, seen)
        except GraphCycleError as e:
            errors.append(str(e))
    return errors


def parse_taxonomy(data: dict[str, Any]) -> CourseTaxonomy:
    errors = check_concepts(data)
    if errors:
        raise ValueError("invalid concept taxonomy:\n  " + "\n  ".join(errors))
    course_id = data["course_id"]
    return CourseTaxonomy(
        course_id=course_id, title=data["title"].strip(), version=int(data.get("version") or 1),
        review_status=str(data.get("review_status") or "draft"),
        concepts=tuple(Concept(id=c["id"], course_id=course_id, name=c["name"].strip(),
                               description=c["description"].strip(), prerequisites=tuple(c["prerequisites"]),
                               status=c["status"]) for c in data["concepts"]),
    )


def load_concepts(course_id: str) -> CourseTaxonomy:
    """Load and validate concepts.yaml for a course. Raises ValueError listing every problem."""
    data = read_yaml(taxonomy_path(course_id))
    if data.get("course_id") != course_id:
        raise ValueError(f"file course_id {data.get('course_id')!r} != {course_id!r}")
    return parse_taxonomy(data)
