# Owner: B
"""B-010: migration 0002 + idempotent course taxonomy loader (DB-backed; needs TEST_DATABASE_URL)."""
import copy
import importlib.util
import pathlib

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.contracts.knowledge import GraphCycleError
from app.db.models_knowledge import Concept, ConceptPrerequisite, Course
from app.knowledge import concepts
from app.knowledge.taxonomy_loader import sync_taxonomy

BASE = {
    "course_id": "tcourse", "title": "Test course", "version": 1, "review_status": "draft",
    "concepts": [
        {"id": "tcourse.a", "name": "A", "description": "a", "prerequisites": [], "status": "active"},
        {"id": "tcourse.b", "name": "B", "description": "b", "prerequisites": ["tcourse.a"], "status": "active"},
        {"id": "tcourse.c", "name": "C", "description": "c", "prerequisites": ["tcourse.a", "tcourse.b"],
         "status": "active"},
    ],
}


def tax(data=None):
    return concepts.parse_taxonomy(copy.deepcopy(data or BASE))


def edges(db, course="tcourse"):
    ids = select(Concept.id).where(Concept.course_id == course)
    return sorted((e.concept_id, e.prerequisite_id)
                  for e in db.scalars(select(ConceptPrerequisite).where(ConceptPrerequisite.concept_id.in_(ids))))


def test_first_load_then_rerun_is_noop(db_session):
    r1 = sync_taxonomy(db_session, tax())
    assert r1.course == "inserted" and r1.concepts_inserted == ["tcourse.a", "tcourse.b", "tcourse.c"]
    assert len(r1.edges_added) == 3 and r1.changed
    db_session.commit()
    r2 = sync_taxonomy(db_session, tax())
    assert not r2.changed and "no changes" in r2.summary()
    assert edges(db_session) == [("tcourse.b", "tcourse.a"), ("tcourse.c", "tcourse.a"), ("tcourse.c", "tcourse.b")]


def test_update_rename_edges_and_deprecate_never_delete(db_session):
    sync_taxonomy(db_session, tax())
    d = copy.deepcopy(BASE)
    d["title"] = "Renamed course"
    d["concepts"][1]["name"] = "B renamed"
    d["concepts"][2]["prerequisites"] = ["tcourse.b"]       # drop c <- a
    del d["concepts"][0]["prerequisites"][:]                # (a has none anyway)
    d["concepts"].append({"id": "tcourse.d", "name": "D", "description": "d",
                          "prerequisites": ["tcourse.c"], "status": "active"})
    r = sync_taxonomy(db_session, tax(d))
    assert r.course == "updated" and r.concepts_updated == ["tcourse.b"] and r.concepts_inserted == ["tcourse.d"]
    assert r.edges_removed == [("tcourse.c", "tcourse.a")] and r.edges_added == [("tcourse.d", "tcourse.c")]

    # remove d from the file: it is deprecated, not deleted, and its edges go
    d2 = copy.deepcopy(d)
    d2["concepts"] = d2["concepts"][:3]
    r = sync_taxonomy(db_session, tax(d2))
    assert r.concepts_deprecated == ["tcourse.d"] and r.edges_removed == [("tcourse.d", "tcourse.c")]
    assert db_session.get(Concept, "tcourse.d").status == "deprecated"
    assert sync_taxonomy(db_session, tax(d2)).changed is False


def test_cycle_fails_before_any_write(db_session):
    # parse_taxonomy already rejects cycles; build the cyclic taxonomy by hand to test the loader's own guard
    t = tax()
    bad = concepts.CourseTaxonomy(course_id=t.course_id, title=t.title, version=1, review_status="draft",
                                  concepts=t.concepts[:1] + (concepts.Concept(
                                      id="tcourse.a2", course_id="tcourse", name="x", description="x",
                                      prerequisites=("tcourse.a2",)),))
    with pytest.raises(GraphCycleError):
        sync_taxonomy(db_session, bad)
    assert db_session.get(Course, "tcourse") is None


def test_db_constraints_course_scoping_and_self_edge(db_session):
    sync_taxonomy(db_session, tax())
    db_session.flush()
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(Concept(id="other.x", course_id="tcourse", name="x"))
            db_session.flush()
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(ConceptPrerequisite(concept_id="tcourse.a", prerequisite_id="tcourse.a"))
            db_session.flush()


def test_rls_enabled_on_taxonomy_tables(db_session):
    rows = dict(db_session.execute(text(
        "select relname, relrowsecurity from pg_class where relname in "
        "('courses','concepts','concept_prerequisites')")).all())
    assert rows == {"courses": True, "concepts": True, "concept_prerequisites": True}


def test_llm_taxonomy_loads_and_misconceptions_wait_for_0003(db_session):
    llm = concepts.load_concepts("llm")
    mis = concepts.read_yaml(concepts.taxonomy_path("llm", "misconceptions"))
    has_table = db_session.execute(text("select to_regclass('misconceptions')")).scalar() is not None
    r = sync_taxonomy(db_session, llm, mis)
    assert len(r.concepts_inserted) == 23 or r.concepts_inserted == []  # [] if a previous run committed it
    if not has_table:
        assert r.misconceptions.startswith("skipped")
    assert len(edges(db_session, "llm")) == 33


def test_invalid_misconceptions_fail_before_any_write(db_session):
    mis = copy.deepcopy(concepts.read_yaml(concepts.taxonomy_path("llm", "misconceptions")))
    mis["misconceptions"][0]["concept_id"] = "llm.not_a_concept"
    with pytest.raises(ValueError, match="invalid misconception taxonomy"):
        sync_taxonomy(db_session, concepts.load_concepts("llm"), mis)
    assert db_session.get(Course, "llm") is None  # validation runs before any write
    with pytest.raises(ValueError, match="course_id"):
        sync_taxonomy(db_session, tax(), {"course_id": "llm", "misconceptions": []})


def _script():
    path = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "load_taxonomy.py"
    spec = importlib.util.spec_from_file_location("load_taxonomy", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_script_dry_run_and_run(db_session, capsys):
    mod = _script()
    factory = lambda: db_session  # the outer test transaction still rolls everything back
    assert mod.main(["--course", "llm", "--dry-run"], session_factory=factory) == 0
    assert "[dry run, rolled back]" in capsys.readouterr().out
    assert mod.main(["--course", "nope_course"], session_factory=factory) == 1


def test_script_refuses_production(monkeypatch, capsys):
    from tests.conftest import set_env
    set_env(ENVIRONMENT="production")
    try:
        assert _script().main(["--course", "llm"], session_factory=lambda: None) == 2
        assert "Refusing" in capsys.readouterr().out
    finally:
        set_env(ENVIRONMENT="development")
