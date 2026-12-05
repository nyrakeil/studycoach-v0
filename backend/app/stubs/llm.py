# Owner: A
"""Stand-in for app.llm.client.call_structured (API_CONTRACTS §4.2)."""
from __future__ import annotations

from typing import Any, Callable, TypeVar, Union

from pydantic import BaseModel, ValidationError

from app.contracts.common import LLMError, LLMErrorKind
from app.contracts.llm import PromptBlock

T = TypeVar("T", bound=BaseModel)

Response = Union[dict, BaseModel, LLMError, Callable[[list[PromptBlock]], Any]]

_responses: dict[str, Response] = {}
calls: list[dict[str, Any]] = []


def register(task: str, response: Response) -> None:
    """Register the reply for `task`: a dict/model (validated against output_model),
    an LLMError instance (raised), or a callable(blocks) returning one of those."""
    _responses[task] = response


def fail(task: str, kind: LLMErrorKind) -> None:
    register(task, LLMError(kind, f"stub failure for {task}"))


def reset() -> None:
    _responses.clear()
    calls.clear()


def call_structured(*, task: str, system: str, blocks: list[PromptBlock],
                    output_model: type[T], max_tokens: int) -> T:
    """Same contract as the real service: returns a validated output_model or raises LLMError."""
    calls.append({"task": task, "blocks": list(blocks), "output_model": output_model, "max_tokens": max_tokens})
    if task not in _responses:
        raise LLMError("unavailable", f"no stub response registered for task {task!r}")
    reply = _responses[task]
    if callable(reply) and not isinstance(reply, (BaseModel, LLMError)):
        reply = reply(list(blocks))
    if isinstance(reply, LLMError):
        raise reply
    data = reply.model_dump() if isinstance(reply, BaseModel) else reply
    try:
        return output_model.model_validate(data)
    except ValidationError as e:
        raise LLMError("invalid_output", f"stub reply does not match {output_model.__name__}") from e
