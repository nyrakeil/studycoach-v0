# Owner: A
"""
Supabase JWT verification (A-012, D-005, D-022/D-024).

- Keys come from the project's JWKS (`<SUPABASE_URL>/auth/v1/.well-known/jwks.json`).
  The project signs with ES256 (verified 2026-12-05). RS256 is accepted only for
  a JWKS key that declares it. HS256 and `none` are always rejected: no shared
  secret is configured, which also rules out HS/RS key-confusion attacks.
- Required claims: `exp`, `sub` (UUID), `iss` == <SUPABASE_URL>/auth/v1,
  `aud` == "authenticated". `role` must be "authenticated".
- JWKS is cached for 10 minutes; an unknown `kid` triggers at most one refetch
  per 30 seconds.
- Identity comes only from the verified token. v1 requests never carry user_id.
"""
from __future__ import annotations

import threading
import time
import uuid
from typing import Any, Optional

import httpx
import jwt
from fastapi import Request
from pydantic import BaseModel

from app.config import get_settings
from app.core.errors import APIError, unauthenticated

ALLOWED_ALGS = ("ES256", "RS256")
JWKS_TTL_S = 600
JWKS_REFETCH_MIN_S = 30
LEEWAY_S = 10


class CurrentUser(BaseModel):
    user_id: uuid.UUID
    email: Optional[str] = None
    role: str


class JWKSCache:
    def __init__(self):
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at = 0.0
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._keys, self._fetched_at = {}, 0.0

    def _fetch(self, url: str) -> None:
        try:
            resp = httpx.get(url, timeout=5.0)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise APIError(503, "dependency_unavailable", "Authentication service unavailable") from exc
        keys: dict[str, jwt.PyJWK] = {}
        for jwk in data.get("keys", []):
            alg, kid = jwk.get("alg"), jwk.get("kid")
            if alg in ALLOWED_ALGS and kid and "verify" in jwk.get("key_ops", ["verify"]):
                try:
                    keys[kid] = jwt.PyJWK(jwk, algorithm=alg)
                except jwt.PyJWTError:
                    continue
        self._keys, self._fetched_at = keys, time.monotonic()

    def get(self, kid: str, url: str) -> Optional[jwt.PyJWK]:
        with self._lock:
            age = time.monotonic() - self._fetched_at
            if not self._keys or age > JWKS_TTL_S or (kid not in self._keys and age > JWKS_REFETCH_MIN_S):
                self._fetch(url)
            return self._keys.get(kid)


jwks_cache = JWKSCache()


def _issuer() -> str:
    base = (get_settings().supabase_url or "").strip().rstrip("/")
    if not base:
        raise APIError(503, "dependency_unavailable", "Authentication is not configured")
    return base + "/auth/v1"


def verify_token(token: str) -> CurrentUser:
    """Verify a Supabase access token. Raises APIError(401) for any invalid token."""
    issuer = _issuer()
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        raise unauthenticated("Invalid token")
    alg, kid = header.get("alg"), header.get("kid")
    if alg not in ALLOWED_ALGS or not isinstance(kid, str):
        raise unauthenticated("Invalid token")

    key = jwks_cache.get(kid, issuer + "/.well-known/jwks.json")
    if key is None or key.algorithm_name != alg:
        raise unauthenticated("Invalid token")

    try:
        claims: dict[str, Any] = jwt.decode(
            token, key=key.key, algorithms=[alg], audience=get_settings().supabase_jwt_audience,
            issuer=issuer, leeway=LEEWAY_S,
            options={"require": ["exp", "sub", "iss", "aud"], "verify_signature": True},
        )
    except jwt.ExpiredSignatureError:
        raise unauthenticated("Token expired")
    except jwt.PyJWTError:
        raise unauthenticated("Invalid token")

    if claims.get("role") != "authenticated":
        raise unauthenticated("Invalid token")
    try:
        user_id = uuid.UUID(str(claims["sub"]))
    except ValueError:
        raise unauthenticated("Invalid token")
    email = claims.get("email") if isinstance(claims.get("email"), str) else None
    return CurrentUser(user_id=user_id, email=email, role="authenticated")


def get_current_user(request: Request) -> CurrentUser:
    """FastAPI dependency for every v1 endpoint except /health."""
    auth = request.headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise unauthenticated()
    return verify_token(token.strip())
