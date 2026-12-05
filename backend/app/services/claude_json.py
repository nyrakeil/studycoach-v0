# backend/app/services/claude_json.py

import json
import logging
from typing import Any, Dict, Optional

from app.config import get_settings
from app.services.claude_models import build_request_params, resolve_model

logger = logging.getLogger(__name__)


class ClaudeResponseError(RuntimeError):
    """
    The API call succeeded but the response can't be used as JSON output.
    `reason` is one of: refusal, max_tokens, empty_response, invalid_json,
    or the unexpected stop_reason itself.
    """

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def _safe_json_loads(text: str) -> Dict[str, Any]:
    """
    Extract the first {...} block and parse it.
    Works even if the model adds extra text.
    """
    text = (text or "").strip()

    if text.startswith("{") and text.endswith("}"):
        return json.loads(text)

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start : end + 1])

    raise ValueError(f"Model did not return valid JSON. Raw: {text[:300]}")


def parse_json_message(msg: Any) -> Dict[str, Any]:
    """
    Check stop_reason before reading content, then parse the text blocks as JSON.
    Raises ClaudeResponseError for refused, truncated, empty or non-JSON replies.
    """
    stop_reason = getattr(msg, "stop_reason", None)
    usage = getattr(msg, "usage", None)
    logger.info(
        "claude call model=%s stop_reason=%s input_tokens=%s output_tokens=%s",
        getattr(msg, "model", None),
        stop_reason,
        getattr(usage, "input_tokens", None),
        getattr(usage, "output_tokens", None),
    )

    if stop_reason == "refusal":
        details = getattr(msg, "stop_details", None)
        category = details.get("category") if isinstance(details, dict) else getattr(details, "category", None)
        raise ClaudeResponseError("refusal", f"Model declined the request (category={category}).")

    if stop_reason == "max_tokens":
        raise ClaudeResponseError(
            "max_tokens",
            f"Response truncated at max_tokens (output_tokens={getattr(usage, 'output_tokens', None)}).",
        )

    if stop_reason not in ("end_turn", "stop_sequence"):
        raise ClaudeResponseError(str(stop_reason), f"Unexpected stop_reason: {stop_reason}")

    text = ""
    for block in getattr(msg, "content", None) or []:
        if getattr(block, "type", None) == "text":
            text += block.text

    if not text.strip():
        raise ClaudeResponseError("empty_response", "Model returned no text content.")

    try:
        return _safe_json_loads(text)
    except ValueError as e:  # includes json.JSONDecodeError
        raise ClaudeResponseError("invalid_json", str(e)) from e


def call_claude_json(
    *,
    system: str,
    prompt: str,
    model: Optional[str] = None,
    max_tokens: int = 700,
    temperature: Optional[float] = 0.2,
) -> Dict[str, Any]:
    """
    Single helper used by all agents. Always returns Dict[str, Any] (parsed JSON).

    model: defaults to the ANTHROPIC_MODEL setting.
    temperature: sent only to models that accept it (see claude_models.py).
    Raises ClaudeResponseError if the reply is refused, truncated, empty or not JSON.
    """
    settings = get_settings()

    api_key = (settings.anthropic_api_key or "").strip()
    if not api_key:
        # Deterministic fallback for dev/demo safety
        return {"error": "ANTHROPIC_API_KEY not set", "fallback": True}

    from app.llm.client import get_client

    # SDK default retries, as before the v1 service existed.
    client = get_client(max_retries=None)
    model_id = model or resolve_model()

    msg = client.messages.create(
        model=model_id,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        **build_request_params(model_id, temperature=temperature),
    )

    return parse_json_message(msg)
