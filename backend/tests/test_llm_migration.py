# backend/tests/test_llm_migration.py
"""
Offline tests for the Anthropic model migration (ANTHROPIC_MODEL, per-model
request parameters, stop_reason handling, JSON parsing, fallbacks).
"""
import json
import os
import uuid
from unittest import mock

import httpx
import pytest

from app import config
from app.services import claude_models, claude_service, drill_service, orchestrator_service
from app.services.claude_json import ClaudeResponseError, call_claude_json
from tests.conftest import BACKEND_DIR, PLACEHOLDER_KEY, set_env

GOOD_DIAG = {
    "mistake_type": "algebra_error",
    "root_cause": "sign flip",
    "corrected_reasoning": "x=13",
    "one_example": "x-3=10 -> 13",
    "memory_unit": {"pattern_key": "k", "summary": "s", "metadata": {}},
}


# ---- 1. configuration -----------------------------------------------------

def test_default_model_is_sonnet_5_5():
    set_env(ANTHROPIC_MODEL=None)
    assert config.get_settings().anthropic_model == "claude-sonnet-5-5"
    assert claude_models.resolve_model() == "claude-sonnet-5-5"


def test_anthropic_model_override():
    set_env(ANTHROPIC_MODEL="claude-sonnet-4-6")
    assert claude_models.resolve_model() == "claude-sonnet-4-6"


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_model_falls_back_to_default(value):
    set_env(ANTHROPIC_MODEL=value)
    assert claude_models.resolve_model() == "claude-sonnet-5-5"


def test_retired_model_not_used_as_literal():
    hits = []
    for root, _, files in os.walk(os.path.join(BACKEND_DIR, "app")):
        for f in files:
            if f.endswith(".py"):
                with open(os.path.join(root, f), encoding="utf-8") as fh:
                    src = fh.read()
                if '"claude-sonnet-4-20250514"' in src or "'claude-sonnet-4-20250514'" in src:
                    hits.append(f)
    assert not hits, hits


# ---- 2. request parameter profiles ---------------------------------------

def test_params_sonnet_5_5():
    p = claude_models.build_request_params("claude-sonnet-5-5", temperature=0.2)
    assert p == {"extra_body": {"thinking": {"type": "between_tools"}, "output_config": {"effort": "low"}}}


@pytest.mark.parametrize("model", ["claude-sonnet-4-6", "claude-opus-4-6", "claude-haiku-4-5", "claude-haiku-4-5-20251001"])
def test_temperature_sent_where_accepted(model):
    assert claude_models.build_request_params(model, temperature=0.2) == {"temperature": 0.2}


@pytest.mark.parametrize("model", ["claude-sonnet-5-5", "claude-sonnet-5", "claude-opus-5-5", "claude-opus-4-8",
                                   "claude-opus-4-7", "claude-haiku-5-5", "claude-fable-5-2"])
def test_temperature_not_sent_where_rejected(model):
    assert "temperature" not in claude_models.build_request_params(model, temperature=0.2)


def test_thinking_settings_only_where_supported():
    always_on = {"claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-fable-5"}
    for m in claude_models._PROFILES:
        t = (claude_models.build_request_params(m).get("extra_body") or {}).get("thinking")
        if m != "claude-sonnet-5-5":
            assert t != {"type": "between_tools"}, m
        if m in always_on:
            assert t != {"type": "disabled"}, m


@pytest.mark.parametrize("model", ["claude-sonnet-9-9", "claude-sonnet-5-5-extra", "some-other-model"])
def test_unknown_model_gets_minimal_params(model):
    assert claude_models.build_request_params(model, temperature=0.2) == {}


def test_temperature_none_never_sent():
    assert claude_models.build_request_params("claude-sonnet-4-6", temperature=None) == {}


# ---- 3. wire-level request through the real SDK --------------------------

def test_wire_default_model(mock_api):
    mock_api.respond(text=json.dumps({"a": 1}))
    out = call_claude_json(system="SYS", prompt="P", max_tokens=260, temperature=0.2)
    body = mock_api.last
    assert out == {"a": 1}
    assert body["model"] == "claude-sonnet-5-5"
    assert body["max_tokens"] == 260
    assert "temperature" not in body
    assert body["thinking"] == {"type": "between_tools"}
    assert body["output_config"] == {"effort": "low"}
    assert body["system"] == "SYS" and body["messages"] == [{"role": "user", "content": "P"}]
    assert mock_api.requests[-1]["headers"].get("anthropic-version") == "2023-06-01"


def test_wire_sonnet_4_6_override(mock_api):
    set_env(ANTHROPIC_MODEL="claude-sonnet-4-6")
    mock_api.respond(text="{}", model="claude-sonnet-4-6")
    call_claude_json(system="S", prompt="P", max_tokens=450, temperature=0.2)
    body = mock_api.last
    assert body["model"] == "claude-sonnet-4-6" and body["temperature"] == 0.2
    assert "thinking" not in body and "output_config" not in body


def test_wire_unknown_model_minimal(mock_api):
    set_env(ANTHROPIC_MODEL="claude-future-model")
    mock_api.respond(text="{}")
    call_claude_json(system="S", prompt="P", max_tokens=300, temperature=0.2)
    assert set(mock_api.last) == {"model", "max_tokens", "system", "messages"}


def test_wire_coach_diagnose_preserves_prompt(mock_api):
    mock_api.respond(text=json.dumps(GOOD_DIAG))
    out = claude_service.diagnose_with_claude("2x=4?", "x=3", "x=2", [])
    body = mock_api.last
    assert out["mistake_type"] == "algebra_error"
    assert body["model"] == "claude-sonnet-5-5" and body["max_tokens"] == 700 and "temperature" not in body
    assert "You are Study Coach. Diagnose the student's answer precisely." in body["system"]
    assert "required_json_schema" in body["messages"][0]["content"]


# ---- 4. response handling / JSON parsing ---------------------------------

def _expect_reason(mock_api, reason, **kw):
    mock_api.respond(**kw)
    with pytest.raises(ClaudeResponseError) as ei:
        call_claude_json(system="S", prompt="P", max_tokens=100)
    assert ei.value.reason == reason


def test_parse_clean_and_wrapped_json(mock_api):
    mock_api.respond(text='{"x": 1}')
    assert call_claude_json(system="S", prompt="P") == {"x": 1}
    mock_api.respond(text='Here you go:\n{"x": 2}\nThanks')
    assert call_claude_json(system="S", prompt="P") == {"x": 2}


def test_parse_ignores_thinking_block(mock_api):
    mock_api.respond(blocks=[{"type": "thinking", "thinking": "", "signature": "sig"},
                             {"type": "text", "text": '{"ok": true}'}])
    assert call_claude_json(system="S", prompt="P") == {"ok": True}


def test_parse_max_tokens(mock_api):
    _expect_reason(mock_api, "max_tokens", text='{"partial": "trunc', stop_reason="max_tokens")


def test_parse_refusal(mock_api):
    _expect_reason(mock_api, "refusal", text="", stop_reason="refusal",
                   stop_details={"type": "refusal", "category": "cyber", "explanation": None})


@pytest.mark.parametrize("kw", [dict(text="   "), dict(blocks=[])])
def test_parse_empty(mock_api, kw):
    _expect_reason(mock_api, "empty_response", **kw)


@pytest.mark.parametrize("text", ["no json here", "{not: valid}"])
def test_parse_invalid_json(mock_api, text):
    _expect_reason(mock_api, "invalid_json", text=text)


def test_parse_unexpected_stop_reason(mock_api):
    _expect_reason(mock_api, "tool_use", text='{"a":1}', stop_reason="tool_use")


# ---- 5. existing fallback behaviour --------------------------------------

def test_no_key_fallbacks_make_no_http_call(mock_api):
    set_env(ANTHROPIC_API_KEY="")
    assert call_claude_json(system="S", prompt="P") == {"error": "ANTHROPIC_API_KEY not set", "fallback": True}
    out = claude_service.diagnose_with_claude("q", "a", None, [])
    assert out["memory_unit"]["pattern_key"] == "setup_missing_anthropic_key"
    assert mock_api.requests == []


def _diag(ca="13", lite=False):
    return orchestrator_service.diagnosis_agent(
        question_text="x-3=10", user_answer="7", correct_answer=ca,
        memories_text="None", language_pref="english", lite_mode=lite, exam_context="none")


def test_diagnosis_success_not_marked_fallback(mock_api):
    mock_api.respond(text=json.dumps(GOOD_DIAG))
    d = _diag()
    assert d["mistake_type"] == "algebra_error" and not d.get("llm_fallback")
    assert mock_api.last["max_tokens"] == 750


def test_diagnosis_no_key_marked(mock_api):
    set_env(ANTHROPIC_API_KEY="")
    d = _diag()
    assert d["llm_fallback"] is True and d["fallback_reason"] == "api_key_missing"
    assert d["mistake_type"] == "fallback_mode"
    assert d["memory_unit"]["metadata"]["fallback"] is True


@pytest.mark.parametrize("kw,reason", [
    (dict(text="", stop_reason="refusal"), "refusal"),
    (dict(text='{"mistake_type": "x"', stop_reason="max_tokens"), "max_tokens"),
    (dict(text="nope"), "invalid_json"),
    (dict(text='{"mistake_type": "x"}'), "invalid_schema"),
])
def test_diagnosis_unusable_reply_marked(mock_api, kw, reason):
    mock_api.respond(**kw)
    d = _diag(ca=None)
    assert d["llm_fallback"] is True and d["fallback_reason"] == reason
    assert d["mistake_type"] == "fallback_mode_no_ca"
    assert reason in d["root_cause"]


def test_diagnosis_network_error_marked(mock_api):
    mock_api.raise_exc = httpx.ConnectError("offline")
    d = _diag()
    assert d["llm_fallback"] is True and d["fallback_reason"].startswith("llm_error:")


def test_tutor_and_drill_fall_back_on_unusable_reply(mock_api):
    mock_api.respond(text='{"minimal_fix": "trunc', stop_reason="max_tokens")
    t = orchestrator_service.tutor_agent(question_text="q", corrected_reasoning="r", mistake_type="m",
                                         language_pref=None, lite_mode=True, exam_context="none")
    assert t["minimal_fix"] == "Apply the correct rule once, cleanly."
    assert mock_api.last["max_tokens"] == 260
    mock_api.respond(text="", stop_reason="refusal")
    d = drill_service.build_drill_from_pattern(pattern_key="algebra_error", pattern_summary="s", lite_mode=True)
    assert d["drill"]["q1"]["expected_answer"] == "B"
    assert mock_api.last["max_tokens"] == 380


def test_tutor_success_lite_trims_checklist(mock_api):
    mock_api.respond(text=json.dumps({"minimal_fix": "fix", "checklist": ["a", "b", "c"]}))
    t = orchestrator_service.tutor_agent(question_text="q", corrected_reasoning="r", mistake_type="m",
                                         language_pref=None, lite_mode=True, exam_context="none")
    assert t == {"minimal_fix": "fix", "checklist": ["a", "b"]}


# ---- 6. orchestration + routes -------------------------------------------

def _orchestrate(mock_api, **respond_kw):
    db = mock.MagicMock()
    row = mock.MagicMock(frequency=1, id="mu-1")
    with mock.patch.object(orchestrator_service, "get_recent_memories", return_value=[]), \
         mock.patch.object(orchestrator_service, "upsert_memory_unit", return_value=row) as upsert:
        mock_api.respond(**respond_kw)
        res, _, _ = orchestrator_service.orchestrate_diagnose(
            db, user_id=uuid.uuid4(), question_text="q", user_answer="a", correct_answer="c",
            language_pref="english", lite_mode=False, include_drill=False)
    return res, upsert


def test_orchestrate_fallback_surfaced(mock_api):
    res, _ = _orchestrate(mock_api, text="", stop_reason="refusal")
    assert res["llm_fallback"] is True and res["fallback_reason"] == "refusal"
    from app.routes_orchestrate import OrchestrateDiagnoseOut
    fields = OrchestrateDiagnoseOut.model_fields
    assert fields["llm_fallback"].default is False and fields["fallback_reason"].default is None


def test_orchestrate_success_not_fallback(mock_api):
    res, _ = _orchestrate(mock_api, text=json.dumps({**GOOD_DIAG, "minimal_fix": "f", "checklist": ["c"]}))
    assert res["llm_fallback"] is False and res["fallback_reason"] is None
    assert res["pattern_key"] == "algebra_error"


def test_coach_diagnose_unusable_reply_502_no_db_write(mock_api):
    from fastapi.testclient import TestClient
    from main import app
    from app.database import get_db
    from app import routes_coach

    import uuid
    from app.core.auth import CurrentUser, get_current_user

    db = mock.MagicMock()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        user_id=uuid.UUID("00000000-0000-0000-0000-000000000001"), role="authenticated")
    try:
        with mock.patch.object(routes_coach, "get_recent_memories", return_value=[]):
            mock_api.respond(text='{"mistake_type": "x', stop_reason="max_tokens")
            r = TestClient(app).post("/coach/diagnose", json={
                "user_id": "00000000-0000-0000-0000-000000000001", "question_text": "q", "user_answer": "a"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 502, r.text
    assert r.json()["detail"] == "LLM response unusable: max_tokens"
    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_orchestrate_fallback_does_not_write_memory(mock_api):
    _, upsert = _orchestrate(mock_api, text="", stop_reason="refusal")
    upsert.assert_not_called()
