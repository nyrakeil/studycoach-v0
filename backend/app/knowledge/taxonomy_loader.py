# Owner: B (P), A (S)
"""
Reusable course taxonomy loader (B-010; DATABASE_SCHEMA §2.1, §7; D-015).

sync_taxonomy() makes the DB match the reviewed YAML for ONE course, idempotently:
  - course row upserted (title);
  - concepts upserted (name, description, status). A concept that is in the DB but no
    longer in the file is set to status='deprecated', never deleted (IDs keep their meaning);
  - the prerequisite edges of the course become exactly the file's edges;
  - misconceptions (A's table, migration 0003) are upserted the same way when that table
    exists, after A's validator (app.intelligence.taxonomy.check_misconceptions) passes.

All validation (IDs, course scoping, acyclic graph, misconception references) happens
BEFORE any write; a cycle or any other problem fails the whole load. The caller owns
the transaction (the CLI commits once at the end, or rolls back with --dry-run).
A second run with an unchanged file reports zero changes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.db.models_knowledge import Concept, ConceptPrerequisite, Course
from app.knowledge.concepts import CourseTaxonomy, topological_order

MISCONCEPTION_COLUMNS = {"id", "course_id", "concept_id", "name", "description", "correct", "status"}


@dataclass
class LoadReport:
    course_id: str
    course: str = "unchanged"                     # inserted | updated | unchanged
    concepts_inserted: list[str] = field(default_factory=list)
    concepts_updated: list[str] = field(default_factory=list)
    concepts_deprecated: list[str] = field(default_factory=list)
    edges_added: list[tuple[str, str]] = field(default_factory=list)
    edges_removed: list[tuple[str, str]] = field(default_factory=list)
    misconceptions: str = "skipped (no misconceptions table yet: migration 0003)"
    misconceptions_inserted: list[str] = field(default_factory=list)
    misconceptions_updated: list[str] = field(default_factory=list)
    misconceptions_deprecated: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.course != "unchanged" or any([
            self.concepts_inserted, self.concepts_updated, self.concepts_deprecated, self.edges_added,
            self.edges_removed, self.misconceptions_inserted, self.misconceptions_updated,
            self.misconceptions_deprecated])

    def summary(self) -> str:
        return (f"{self.course_id}: course {self.course}; concepts +{len(self.concepts_inserted)} "
                f"~{len(self.concepts_updated)} deprecated {len(self.concepts_deprecated)}; edges "
                f"+{len(self.edges_added)} -{len(self.edges_removed)}; misconceptions: {self.misconceptions} "
                f"(+{len(self.misconceptions_inserted)} ~{len(self.misconceptions_updated)} "
                f"deprecated {len(self.misconceptions_deprecated)})"
                + ("" if self.changed else " -> no changes"))


def _misconceptions_table_ready(db: Session) -> Optional[str]:
    """None if A's table is usable, otherwise the reason to skip."""
    insp = inspect(db.connection())
    if not insp.has_table("misconceptions"):
        return "skipped (no misconceptions table yet: migration 0003)"
    cols = {c["name"] for c in insp.get_columns("misconceptions")}
    missing = MISCONCEPTION_COLUMNS - cols
    if missing:
        return f"skipped (misconceptions table lacks columns {sorted(missing)})"
    return None


def sync_taxonomy(db: Session, tax: CourseTaxonomy,
                  misconceptions: Optional[dict[str, Any]] = None) -> LoadReport:
    """Validate, then upsert. Does not commit. Raises ValueError (nothing written) on invalid input."""
    # ---- validate everything first ------------------------------------------------
    topological_order(tax.edges, tax.ids)  # GraphCycleError (a ValueError) on a cycle
    if misconceptions is not None:
        from app.intelligence.taxonomy import check_misconceptions  # A's public validator (D-023)

        if misconceptions.get("course_id") != tax.course_id:
            raise ValueError(f"misconceptions course_id {misconceptions.get('course_id')!r} != {tax.course_id!r}")
        errors = check_misconceptions(misconceptions, concept_ids=tax.ids)
        if errors:
            raise ValueError("invalid misconception taxonomy:\n  " + "\n  ".join(errors))

    report = LoadReport(course_id=tax.course_id)

    # ---- course -------------------------------------------------------------------------
    course = db.get(Course, tax.course_id)
    if course is None:
        db.add(Course(id=tax.course_id, title=tax.title))
        report.course = "inserted"
    elif course.title != tax.title:
        course.title = tax.title
        report.course = "updated"
    db.flush()

    # ---- concepts -----------------------------------------------------------------------
    existing = {c.id: c for c in db.scalars(select(Concept).where(Concept.course_id == tax.course_id))}
    for c in tax.concepts:
        row = existing.get(c.id)
        if row is None:
            db.add(Concept(id=c.id, course_id=tax.course_id, name=c.name, description=c.description,
                           status=c.status))
            report.concepts_inserted.append(c.id)
        elif (row.name, row.description, row.status) != (c.name, c.description, c.status):
            row.name, row.description, row.status = c.name, c.description, c.status
            report.concepts_updated.append(c.id)
    for cid, row in existing.items():
        if cid not in set(tax.ids) and row.status != "deprecated":
            row.status = "deprecated"
            report.concepts_deprecated.append(cid)
    db.flush()

    # ---- prerequisite edges (exactly the file's edges for this course) -------------------
    course_ids = set(existing) | set(tax.ids)
    current = {(e.concept_id, e.prerequisite_id): e for e in db.scalars(
        select(ConceptPrerequisite).where(ConceptPrerequisite.concept_id.in_(course_ids)))}
    wanted = set(tax.edges)
    for edge in sorted(wanted - set(current)):
        db.add(ConceptPrerequisite(concept_id=edge[0], prerequisite_id=edge[1]))
        report.edges_added.append(edge)
    for edge in sorted(set(current) - wanted):
        db.delete(current[edge])
        report.edges_removed.append(edge)
    db.flush()

    # ---- misconceptions (A's table, when present) -----------------------------------------
    if misconceptions is not None:
        skip = _misconceptions_table_ready(db)
        if skip:
            report.misconceptions = skip
        else:
            _sync_misconceptions(db, tax.course_id, misconceptions["misconceptions"], report)
            report.misconceptions = "synced"
    return report


def _sync_misconceptions(db: Session, course_id: str, items: list[dict[str, Any]], report: LoadReport) -> None:
    rows = db.execute(text("SELECT id, concept_id, name, description, correct, status FROM misconceptions "
                           "WHERE course_id = :c"), {"c": course_id}).mappings().all()
    existing = {r["id"]: r for r in rows}
    file_ids = set()
    for m in items:
        file_ids.add(m["id"])
        values = {k: m[k] for k in ("id", "concept_id", "name", "description", "correct", "status")}
        row = existing.get(m["id"])
        if row is None:
            db.execute(text("INSERT INTO misconceptions (id, course_id, concept_id, name, description, correct, status) "
                            "VALUES (:id, :course_id, :concept_id, :name, :description, :correct, :status)"),
                       {**values, "course_id": course_id})
            report.misconceptions_inserted.append(m["id"])
        elif any(row[k] != values[k] for k in values if k != "id"):
            if row["concept_id"] != values["concept_id"]:
                raise ValueError(f"{m['id']}: concept_id changed ({row['concept_id']} -> {values['concept_id']}); "
                                 "IDs never change meaning (D-015): deprecate and add a new ID instead")
            db.execute(text("UPDATE misconceptions SET name=:name, description=:description, correct=:correct, "
                            "status=:status WHERE id=:id"), values)
            report.misconceptions_updated.append(m["id"])
    for mid, row in existing.items():
        if mid not in file_ids and row["status"] != "deprecated":
            db.execute(text("UPDATE misconceptions SET status='deprecated' WHERE id=:id"), {"id": mid})
            report.misconceptions_deprecated.append(mid)
