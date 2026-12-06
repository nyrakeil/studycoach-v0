# backend/tests/intelligence/test_profile_api.py
"""A-024: profile API (identity, taxonomy 404s, mastery seam to B), without a DB."""
import sys
import types
import uuid
from datetime import datetime, timezone
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import profile as profile_api
from app.contracts.common import ConceptRef
from app.contracts.mastery import MasteryEstimate
from app.contracts.memory import MisconceptionStat
from app.core.auth import CurrentUser, get_current_user
from app.database import get_db
from app.intelligence import providers, taxonomy
from main import app

USER = uuid.uuid4()
NOW = datetime.now(timezone.utc)
MIS = taxonomy.course_misconceptions("llm")[0]


def client():
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(user_id=USER, role="authenticated")
    app.dependency_overrides[get_db] = lambda: mock.MagicMock()
    return TestClient(app, raise_server_exceptions=False)


def teardown_function():
    app.dependency_overrides.clear()


def stat(mid=MIS.misconception_id, cid=MIS.concept_id, count=2):
    return MisconceptionStat(misconception_id=mid, concept_id=cid, count=count, first_seen=NOW, last_seen=NOW)


def patched(stats=(), unverified=0, mastery=None):
    return (mock.patch.object(profile_api.memory, "learner_misconceptions", return_value=list(stats)),
            mock.patch.object(profile_api.memory, "unverified_count", return_value=unverified),
            mock.patch.object(profile_api.providers, "course_mastery", return_value=mastery))


def test_requires_auth():
    r = TestClient(app, raise_server_exceptions=False).get("/api/v1/profile?course_id=llm")
    assert r.status_code in (401, 503)


def test_profile_without_mastery_engine():
    a, b, c = patched(stats=[stat()], unverified=3, mastery=None)
    with a as lm, b as uc, c as cm:
        r = client().get("/api/v1/profile?course_id=llm")
    assert r.status_code == 200
    body = r.json()
    assert body["mastery_available"] is False and body["mastery"] == []
    assert body["unverified_count"] == 3 and body["recent_attempts"] == []
    assert body["misconceptions"][0]["name"] == MIS.name
    for m in (lm, uc, cm):  # identity from the token only
        assert m.call_args.kwargs["user_id"] == USER and m.call_args.kwargs["course_id"] == "llm"


def test_profile_with_mastery():
    est = MasteryEstimate(concept_id=MIS.concept_id, p_mastery=0.2, n_observations=1, distinct_items=1,
                          state="insufficient_evidence")
    a, b, c = patched(mastery=[est])
    with a, b, c:
        body = client().get("/api/v1/profile?course_id=llm").json()
    assert body["mastery_available"] is True
    assert body["mastery"][0]["state"] == "insufficient_evidence"


def test_deprecated_or_unknown_stat_ids_are_hidden():
    a, b, c = patched(stats=[stat(), stat(mid="llm.sdpa.not_in_taxonomy")])
    with a, b, c:
        body = client().get("/api/v1/profile?course_id=llm").json()
    assert [m["misconception_id"] for m in body["misconceptions"]] == [MIS.misconception_id]


def test_unknown_course_is_404_and_not_cached():
    a, b, c = patched()
    with a, b, c as cm:
        r = client().get("/api/v1/profile?course_id=nosuchcourse")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert not cm.called
    assert "nosuchcourse" not in taxonomy._CACHE


@pytest.mark.parametrize("course", ["LLM", "llm;drop", "a" * 65, ""])
def test_malformed_course_is_422(course):
    assert client().get(f"/api/v1/profile?course_id={course}").status_code == 422


def test_observations_maps_source_ids():
    sid, sub = uuid.uuid4(), uuid.uuid4()
    rows = [{"observed_at": NOW, "source_type": "attempt", "source_id": sid, "confidence": 0.9},
            {"observed_at": NOW, "source_type": "assessment", "source_id": sub, "confidence": 0.8}]
    with mock.patch.object(profile_api.memory, "observation_history", return_value=rows) as oh:
        r = client().get(f"/api/v1/profile/misconceptions/{MIS.misconception_id}/observations")
    assert r.status_code == 200
    out = r.json()
    assert out[0]["attempt_id"] == str(sid) and out[0]["submission_id"] is None
    assert out[1]["submission_id"] == str(sub) and out[1]["attempt_id"] is None
    assert oh.call_args.kwargs == {"user_id": USER, "misconception_id": MIS.misconception_id}


@pytest.mark.parametrize("mid", ["llm.sdpa.not_in_taxonomy", "nosuch.course.thing", "BAD"])
def test_observations_unknown_misconception_404(mid):
    with mock.patch.object(profile_api.memory, "observation_history") as oh:
        r = client().get(f"/api/v1/profile/misconceptions/{mid}/observations")
    assert r.status_code == 404 and not oh.called


# ---- providers seam ---------------------------------------------------------

def test_course_mastery_none_without_b_modules(monkeypatch):
    # B's modules exist since the merge: simulate their absence (patched by B in PR #3, approved by the human)
    monkeypatch.setattr(providers, "_optional_module", lambda name: None)
    assert providers.course_mastery(mock.MagicMock(), user_id=USER, course_id="llm") is None


def test_course_mastery_uses_b_interfaces(monkeypatch):
    est = MasteryEstimate(concept_id="llm.sdpa", p_mastery=0.9, n_observations=4, distinct_items=2, state="mastered")
    graph = types.ModuleType(providers.B_GRAPH)
    graph.list_concepts = lambda db, course_id: [ConceptRef(concept_id="llm.sdpa", name="SDPA"),
                                                 ConceptRef(concept_id="llm.rag", name="RAG")]
    mastery = types.ModuleType(providers.B_MASTERY)
    calls = {}

    def get_mastery(db, *, user_id, concept_ids):
        calls.update(user_id=user_id, concept_ids=concept_ids)
        return {"llm.sdpa": est}

    mastery.get_mastery = get_mastery
    monkeypatch.setitem(sys.modules, providers.B_GRAPH, graph)
    monkeypatch.setitem(sys.modules, providers.B_MASTERY, mastery)
    out = providers.course_mastery(mock.MagicMock(), user_id=USER, course_id="llm")
    assert out == [est]
    assert calls == {"user_id": USER, "concept_ids": ["llm.sdpa", "llm.rag"]}


def test_unrelated_import_error_propagates(monkeypatch):
    def boom(name):
        raise ModuleNotFoundError("No module named 'numpy'", name="numpy")
    monkeypatch.setattr(providers.importlib, "import_module", boom)
    with pytest.raises(ModuleNotFoundError):
        providers.course_mastery(mock.MagicMock(), user_id=USER, course_id="llm")
