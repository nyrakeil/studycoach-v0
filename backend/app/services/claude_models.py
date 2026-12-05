# backend/app/services/claude_models.py
"""
Model selection + model-specific Messages API parameters, in one place.

The model comes from the ANTHROPIC_MODEL setting (default: claude-sonnet-5-5).
Every call site builds its request parameters through `build_request_params`,
so switching models via the environment never sends a parameter the selected
model rejects.

Rules below were checked against the official Anthropic docs on 2026-12-05
(models overview, model deprecations, thinking, effort). They assume the API
version the pinned SDK sends (anthropic==0.34.2 -> anthropic-version 2023-06-01).

- temperature: a non-default value returns a 400 on Claude 4.7 and later models,
  so it is only sent to models that still accept it.
- thinking: counts toward max_tokens. The call sites use small max_tokens budgets
  (260-750) for short JSON replies, so where a model allows it, thinking is kept
  off (or minimal), matching how claude-sonnet-4-20250514 behaved.
- Models not listed get the minimal request (model, max_tokens, system, messages),
  which every current model accepts.
"""

import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

from app.config import DEFAULT_ANTHROPIC_MODEL, get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModelProfile:
    # Model accepts a non-default `temperature` (on API version 2023-06-01).
    accepts_temperature: bool = False
    # Sent as `thinking` to turn thinking off where the model allows it.
    thinking: Optional[Dict[str, Any]] = None
    # Sent as `output_config.effort`.
    effort: Optional[str] = None
    # Supports structured outputs (`output_config.format` json_schema). Every
    # model listed below does (Anthropic docs, 2026-12-05); unknown models don't
    # get it and rely on prompt instructions + Pydantic validation.
    structured_outputs: bool = True


_PROFILES: Dict[str, ModelProfile] = {
    # Thinking on by default; "disabled" is a 400. "between_tools" turns it off
    # (allowed at effort high or below, no other field inside `thinking`).
    "claude-sonnet-5-5": ModelProfile(thinking={"type": "between_tools"}, effort="low"),
    # Thinking on by default; "disabled" accepted.
    "claude-sonnet-5": ModelProfile(thinking={"type": "disabled"}),
    "claude-haiku-5-5": ModelProfile(thinking={"type": "disabled"}),
    # Thinking cannot be turned off; low effort keeps it short.
    "claude-opus-5-5": ModelProfile(effort="low"),
    "claude-opus-5": ModelProfile(effort="low"),
    "claude-fable-5-2": ModelProfile(effort="low"),
    "claude-fable-5-1": ModelProfile(effort="low"),
    "claude-fable-5": ModelProfile(effort="low"),
    # Thinking off unless requested; non-default temperature rejected.
    "claude-opus-4-8": ModelProfile(),
    "claude-opus-4-7": ModelProfile(),
    # Thinking off unless requested; temperature accepted.
    "claude-sonnet-4-6": ModelProfile(accepts_temperature=True),
    "claude-opus-4-6": ModelProfile(accepts_temperature=True),
    "claude-haiku-4-5": ModelProfile(accepts_temperature=True),
}

_DATE_SUFFIX = re.compile(r"-\d{8}$")


def resolve_model() -> str:
    """The model to use: ANTHROPIC_MODEL if set and non-empty, else the default."""
    configured = (get_settings().anthropic_model or "").strip()
    return configured or DEFAULT_ANTHROPIC_MODEL


def get_model_profile(model: str) -> Optional[ModelProfile]:
    """Exact match on the model ID, ignoring a trailing -YYYYMMDD snapshot date."""
    key = _DATE_SUFFIX.sub("", (model or "").strip())
    return _PROFILES.get(key)


def build_request_params(
    model: str,
    *,
    temperature: Optional[float] = None,
    json_schema: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Extra keyword arguments for client.messages.create(), beyond
    model / max_tokens / system / messages.

    `thinking` and `output_config` go through `extra_body` because the pinned
    SDK (0.34.2) has no typed arguments for them.
    """
    profile = get_model_profile(model)
    if profile is None:
        logger.warning(
            "No request profile for model %r; sending minimal parameters "
            "(no temperature/thinking/output_config).",
            model,
        )
        return {}

    params: Dict[str, Any] = {}
    if temperature is not None and profile.accepts_temperature:
        params["temperature"] = temperature

    extra_body: Dict[str, Any] = {}
    if profile.thinking is not None:
        extra_body["thinking"] = dict(profile.thinking)
    output_config: Dict[str, Any] = {}
    if profile.effort is not None:
        output_config["effort"] = profile.effort
    if json_schema is not None and profile.structured_outputs:
        output_config["format"] = {"type": "json_schema", "schema": json_schema}
    if output_config:
        extra_body["output_config"] = output_config
    if extra_body:
        params["extra_body"] = extra_body

    return params
