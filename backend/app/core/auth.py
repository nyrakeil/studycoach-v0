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
  per 30 seconds. Fetch failures back off for 30 s; one thread fetches at a time
  (JWKSCache, D-041).
- Identity comes only from the verified token. v1 requests never carry user_id.
"""
from __future__ import annotations

import logging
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

logger = logging.getLogger(__name__)

ALLOWED_ALGS = ("ES256", "RS256")
JWKS_TTL_S = 600          # normal refresh interval
JWKS_REFETCH_MIN_S = 30   # an unknown kid triggers at most one refetch per 30 s
JWKS_FAIL_BACKOFF_S = 30  # after a failed or empty fetch, no new fetch for 30 s
JWKS_STALE_MAX_S = 86400  # keep serving last good keys for up to 24 h if refreshes fail
JWKS_WAIT_S = 6.0         # how long a request waits for another thread's fetch
MAX_KEYS = 20
LEEWAY_S = 10


class CurrentUser(BaseModel):
    user_id: uuid.UUID
    email: Optional[str] = None
    role: str


def _alg_of(jwk: dict[str, Any]) -> Optional[str]:
    """Declared alg, or the only one we accept for the key type when `alg` is absent."""
    alg = jwk.get("alg")
    if alg is not None:
        return alg if alg in ALLOWED_ALGS else None
    if jwk.get("kty") == "EC" and jwk.get("crv") == "P-256":
        return "ES256"
    if jwk.get("kty") == "RSA":
        return "RS256"
    return None


def _usable(jwk: dict[str, Any]) -> bool:
    return jwk.get("use", "sig") == "sig" and "verify" in jwk.get("key_ops", ["verify"])


class JWKSCache:
    """
    Thread-safe JWKS cache (M1 hardening, D-041).

    - Single flight: one thread fetches; others wait up to JWKS_WAIT_S for its result.
      The network call happens outside the lock.
    - Failures and empty key sets are remembered for JWKS_FAIL_BACKOFF_S, so an outage
      or a misconfigured URL costs one outbound call per 30 s, not one per request.
    - If a refresh fails, the last good keys keep working for up to JWKS_STALE_MAX_S.
    - No usable keys at all -> 503 (auth unavailable), not 401.
    """

    def __init__(self, clock=time.monotonic, fetcher=None):
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at = 0.0      # last successful fetch with at least one key
        self._failed_at = None      # last failed/empty fetch
        self._fetching = False
        self._cond = threading.Condition()
        self._clock = clock
        self._fetcher = fetcher

    def reset(self) -> None:
        with self._cond:
            self._keys, self._fetched_at, self._failed_at, self._fetching = {}, 0.0, None, False

    def _download(self, url: str) -> dict[str, jwt.PyJWK]:
        if self._fetcher is not None:
            data = self._fetcher(url)
        else:
            resp = httpx.get(url, timeout=5.0)
            resp.raise_for_status()
            data = resp.json()
        keys: dict[str, jwt.PyJWK] = {}
        for jwk in (data.get("keys") or [])[:MAX_KEYS] if isinstance(data, dict) else []:
            if not isinstance(jwk, dict):
                continue
            alg, kid = _alg_of(jwk), jwk.get("kid")
            if alg and isinstance(kid, str) and kid and _usable(jwk):
                try:
                    keys[kid] = jwt.PyJWK(jwk, algorithm=alg)
                except jwt.PyJWTError:
                    continue
        return keys

    def _needs_fetch(self, kid: str, now: float) -> bool:
        if self._failed_at is not None and now - self._failed_at < JWKS_FAIL_BACKOFF_S:
            return False
        if not self._keys:
            return True
        age = now - self._fetched_at
        return age > JWKS_TTL_S or (kid not in self._keys and age > JWKS_REFETCH_MIN_S)

    def get(self, kid: str, url: str) -> Optional[jwt.PyJWK]:
        with self._cond:
            if self._fetching:  # another request is fetching: wait for its result
                self._cond.wait_for(lambda: not self._fetching, timeout=JWKS_WAIT_S)
                return self._lookup(kid)
            if not self._needs_fetch(kid, self._clock()):
                return self._lookup(kid)
            self._fetching = True

        keys: dict[str, jwt.PyJWK] = {}
        try:
            keys = self._download(url)  # outside the lock
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            logger.warning("JWKS fetch failed (%s)", type(exc).__name__)
        finally:
            with self._cond:
                if keys:
                    self._keys, self._fetched_at, self._failed_at = keys, self._clock(), None
                else:
                    self._failed_at = self._clock()
                self._fetching = False
                self._cond.notify_all()
        with self._cond:
            return self._lookup(kid)

    def _lookup(self, kid: str) -> Optional[jwt.PyJWK]:
        """Caller holds the lock."""
        if not self._keys or self._clock() - self._fetched_at > JWKS_STALE_MAX_S:
            raise APIError(503, "dependency_unavailable", "Authentication service unavailable")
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
