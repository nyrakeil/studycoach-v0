# backend/tests/conftest.py
"""
Offline test setup. No network, no real credentials, no database.

- Placeholder env vars are set BEFORE the app is imported, so a developer's
  real backend/.env (API key, production DATABASE_URL) is never used.
- Settings are told not to read .env at all during tests.
- The real anthropic SDK is used, with an httpx MockTransport, so request
  serialization and response parsing are exercised without any API call.
"""
import json
import os
import sys

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

PLACEHOLDER_KEY = "sk-ant-offline-placeholder"

os.environ["DATABASE_URL"] = "postgresql://placeholder:placeholder@127.0.0.1:1/placeholder"
os.environ["ANTHROPIC_API_KEY"] = PLACEHOLDER_KEY
os.environ["ANTHROPIC_MODEL"] = ""  # empty -> default model; overrides any value in .env
os.environ["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:9"  # safety net: never reach the real API

import httpx  # noqa: E402
import anthropic  # noqa: E402
from app import config  # noqa: E402

# Never read backend/.env during tests.
config.Settings.model_config["env_file"] = None
config.get_settings.cache_clear()


def set_env(**kw):
    """Set/unset env vars and rebuild cached settings."""
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    config.get_settings.cache_clear()


def message_body(*, text=None, stop_reason="end_turn", blocks=None, stop_details=None, model="claude-sonnet-5-5"):
    content = blocks if blocks is not None else ([{"type": "text", "text": text}] if text is not None else [])
    body = {
        "id": "msg_offline",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 50},
    }
    if stop_details is not None:
        body["stop_details"] = stop_details
    return body


class MockAnthropicAPI:
    """Captures requests and returns a configurable Messages API response."""

    def __init__(self):
        self.requests = []
        self.next_body = message_body(text="{}")
        self.queue = []  # optional list of (status, body) served before next_body
        self.raise_exc = None

    def respond(self, **kw):
        self.next_body = message_body(**kw)

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.raise_exc is not None:
            raise self.raise_exc
        self.requests.append({"headers": dict(request.headers), "body": json.loads(request.content)})
        if self.queue:
            status, body = self.queue.pop(0)
            return httpx.Response(status, json=body)
        return httpx.Response(200, json=self.next_body)

    @property
    def last(self):
        return self.requests[-1]["body"]


@pytest.fixture
def mock_api(monkeypatch):
    api = MockAnthropicAPI()
    real = anthropic.Anthropic

    def factory(**kw):
        kw.pop("max_retries", None)
        kw.pop("timeout", None)
        return real(**kw, http_client=httpx.Client(transport=httpx.MockTransport(api.handler)), max_retries=0)

    monkeypatch.setattr(anthropic, "Anthropic", factory)
    yield api


@pytest.fixture(autouse=True)
def _reset_env():
    set_env(ANTHROPIC_MODEL="", ANTHROPIC_API_KEY=PLACEHOLDER_KEY)
    yield
    set_env(ANTHROPIC_MODEL="", ANTHROPIC_API_KEY=PLACEHOLDER_KEY)
