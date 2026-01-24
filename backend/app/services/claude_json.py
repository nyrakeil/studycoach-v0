# backend/app/services/claude_json.py

import json
from typing import Any, Dict

from app.config import get_settings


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


def call_claude_json(
    *,
    system: str,
    prompt: str,
    model: str = "claude-sonnet-4-20250514",
    max_tokens: int = 700,
    temperature: float = 0.2,
) -> Dict[str, Any]:
    """
    Single helper used by all agents. Always returns Dict[str, Any] (parsed JSON).
    """
    settings = get_settings()

    api_key = (settings.anthropic_api_key or "").strip()
    if not api_key:
        # Deterministic fallback for dev/demo safety
        return {"error": "ANTHROPIC_API_KEY not set", "fallback": True}

    from anthropic import Anthropic

    client = Anthropic(api_key=api_key)

    msg = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    )

    text = ""
    for block in msg.content:
        if getattr(block, "type", None) == "text":
            text += block.text

    return _safe_json_loads(text)
