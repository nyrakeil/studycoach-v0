# Owner: A
"""
call_structured (API_CONTRACTS §4.2, A-011).

- Model from ANTHROPIC_MODEL; per-model parameters from claude_models (no
  temperature where rejected, thinking kept minimal).
- Structured outputs (`output_config.format` json_schema) where the model
  supports them; the response is ALWAYS validated with Pydantic as well.
- stop_reason is checked before content is read.
- Retries: the SDK retries 429/5xx/connection errors (max_retries=2). One
  repair retry for invalid output. No retry for refusals or truncation.
- Every failure raises LLMError(kind). Callers must never persist anything as
  evidence when LLMError is raised.
- Logs task, model, stop_reason, token usage and latency; never prompt text.

Uses anthropic==0.34.2 through `extra_body` (D-003: stay on 0.34.2).
"""
from __future__ import annotations

import copy
import json
import logging
import time
from typing import Any, Optional, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.contracts.common import LLMError
from app.contracts.llm import PromptBlock
from app.llm.models import build_request_params, get_model_profile, resolve_model
from app.llm.prompts import render_blocks, system_prompt

logger = logging.getLogger(__name__)
# One structured record per API response, for evaluation and cost accounting (D-048).
# Consumers read record.llm_usage; the message text is not a parsing contract.
usage_logger = logging.getLogger("app.llm.usage")

T = TypeVar("T", bound=BaseModel)

SDK_MAX_RETRIES = 2
TIMEOUT_S = 60.0
REPAIR_ATTEMPTS = 1

# JSON-schema keywords structured outputs do not support; Pydantic enforces them after the call.
_UNSUPPORTED_KEYWORDS = {
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
    "minLength", "maxLength", "pattern", "minItems", "maxItems", "uniqueItems", "default",
}


def get_client(*, max_retries: Optional[int] = SDK_MAX_RETRIES):
    """The single place an Anthropic client is created. Raises LLMError if no key is set."""
    key = (get_settings().anthropic_api_key or "").strip()
    if not key:
        raise LLMError("unavailable", "ANTHROPIC_API_KEY not set")
    import anthropic  # looked up at call time so tests can patch anthropic.Anthropic

    kwargs: dict[str, Any] = {"api_key": key, "timeout": TIMEOUT_S}
    if max_retries is not None:
        kwargs["max_retries"] = max_retries
    return anthropic.Anthropic(**kwargs)


def output_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic JSON schema reduced to what structured outputs accept."""
    schema = copy.deepcopy(model.model_json_schema())

    def clean(node: Any) -> Any:
        if isinstance(node, dict):
            for k in list(node):
                if k in _UNSUPPORTED_KEYWORDS:
                    del node[k]
            if node.get("type") == "object" or "properties" in node:
                node["additionalProperties"] = False
            for v in node.values():
                clean(v)
        elif isinstance(node, list):
            for v in node:
                clean(v)
        return node

    return clean(schema)


def _map_api_error(exc: Exception) -> LLMError:
    import anthropic

    if isinstance(exc, anthropic.RateLimitError):
        return LLMError("rate_limited", "upstream rate limit")
    if isinstance(exc, (anthropic.APIConnectionError, anthropic.APITimeoutError, anthropic.InternalServerError)):
        return LLMError("unavailable", type(exc).__name__)
    if isinstance(exc, anthropic.APIStatusError):
        status = getattr(exc, "status_code", None)
        if status == 529:
            return LLMError("unavailable", "overloaded")
        return LLMError("unavailable", f"api_status_{status}")
    return LLMError("unavailable", type(exc).__name__)


def _text_of(msg: Any) -> str:
    return "".join(b.text for b in (getattr(msg, "content", None) or []) if getattr(b, "type", None) == "text")


def _validation_summary(err: Exception) -> str:
    """Field paths and messages only: never echoes input values back."""
    if isinstance(err, ValidationError):
        items = [f"{'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['msg']}" for e in err.errors()[:10]]
        return "; ".join(items)
    return "output was not a single valid JSON object"


def _parse(text: str, output_model: type[T]) -> T:
    text = text.strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object")
    return output_model.model_validate(json.loads(text[start:end + 1]))


def call_structured(*, task: str, system: str, blocks: list[PromptBlock],
                    output_model: type[T], max_tokens: int) -> T:
    """Returns a validated `output_model` instance or raises LLMError."""
    client = get_client()
    model_id = resolve_model()
    profile = get_model_profile(model_id)
    schema = output_schema(output_model)
    use_format = profile is not None and profile.structured_outputs

    sys_text = system_prompt(system)
    if not use_format:
        sys_text += "\n\nReturn ONLY a JSON object matching this JSON schema, no prose:\n" + json.dumps(schema)
    messages: list[dict[str, Any]] = [{"role": "user", "content": render_blocks(blocks)}]
    params = build_request_params(model_id, json_schema=schema if use_format else None)

    for attempt in range(REPAIR_ATTEMPTS + 1):
        t0 = time.perf_counter()
        try:
            msg = client.messages.create(model=model_id, max_tokens=max_tokens, system=sys_text,
                                         messages=messages, **params)
        except Exception as exc:  # anthropic / httpx errors after SDK retries
            err = _map_api_error(exc)
            logger.warning("llm task=%s model=%s failed kind=%s (%s)", task, model_id, err.kind, type(exc).__name__)
            raise err from exc

        usage = getattr(msg, "usage", None)
        stop = getattr(msg, "stop_reason", None)
        logger.info("llm task=%s model=%s attempt=%d stop_reason=%s input_tokens=%s output_tokens=%s ms=%d",
                    task, getattr(msg, "model", model_id), attempt, stop,
                    getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None),
                    int((time.perf_counter() - t0) * 1000))

        usage_logger.info("llm usage task=%s", task, extra={"llm_usage": {
            "task": task, "model": getattr(msg, "model", model_id), "attempt": attempt, "stop_reason": stop,
            "input_tokens": getattr(usage, "input_tokens", None), "output_tokens": getattr(usage, "output_tokens", None),
            "latency_ms": int((time.perf_counter() - t0) * 1000)}})

        if stop == "refusal":
            raise LLMError("refusal", "model declined the request")
        if stop == "max_tokens":
            raise LLMError("truncated", f"output truncated at max_tokens={max_tokens}")
        if stop not in ("end_turn", "stop_sequence"):
            raise LLMError("invalid_output", f"unexpected stop_reason {stop}")

        text = _text_of(msg)
        try:
            return _parse(text, output_model)
        except (ValueError, ValidationError) as exc:  # JSONDecodeError is a ValueError
            summary = _validation_summary(exc)
            logger.warning("llm task=%s invalid output (attempt %d): %s", task, attempt, summary)
            if attempt >= REPAIR_ATTEMPTS:
                raise LLMError("invalid_output", summary) from exc
            messages = messages + [
                {"role": "assistant", "content": text or "(empty)"},
                {"role": "user", "content": "Your previous reply did not validate: " + summary
                 + ". Reply again with ONLY the corrected JSON object."},
            ]
    raise LLMError("invalid_output", "unreachable")  # pragma: no cover
