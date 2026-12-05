# Owner: A
"""X-Request-ID: echo a well-formed client value, otherwise generate one (API_CONTRACTS §1)."""
from __future__ import annotations

import re
import uuid

_VALID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
HEADER = "X-Request-ID"


def request_id_from(scope_or_request) -> str:
    state = scope_or_request.get("state") if isinstance(scope_or_request, dict) else None
    if state is None:
        state = getattr(scope_or_request, "scope", {}).get("state", {})
    return (state or {}).get("request_id", "")


class RequestIDMiddleware:
    """Pure ASGI middleware (no BaseHTTPMiddleware buffering)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = ""
        for k, v in scope.get("headers", []):
            if k == b"x-request-id":
                incoming = v.decode("latin-1")
                break
        rid = incoming if _VALID.match(incoming) else str(uuid.uuid4())
        scope.setdefault("state", {})["request_id"] = rid

        async def send_with_header(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", rid.encode()))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_header)
