# backend/tests/core/test_auth.py
"""A-012: Supabase ES256 JWT verification and GET /api/v1/me."""
import base64
import json
import time
import uuid

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi.testclient import TestClient

from app.core import auth
from main import app
from tests.conftest import set_env

SUPABASE = "https://testproject.supabase.co"
ISS = SUPABASE + "/auth/v1"
USER = uuid.uuid4()
KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())
KID = "test-kid-1"


def _jwk(private_key, kid=KID, alg="ES256"):
    j = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key()))
    j.update({"kid": kid, "alg": alg, "use": "sig", "key_ops": ["verify"]})
    return j


class FakeJWKS:
    def __init__(self):
        self.keys = [_jwk(KEY)]
        self.fetches = 0
        self.fail = False

    def get(self, url, timeout=None):
        self.fetches += 1
        assert url == ISS + "/.well-known/jwks.json"
        if self.fail:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={"keys": self.keys}, request=httpx.Request("GET", url))


@pytest.fixture(autouse=True)
def jwks(monkeypatch):
    set_env(SUPABASE_URL=SUPABASE)
    fake = FakeJWKS()
    monkeypatch.setattr(auth.httpx, "get", fake.get)
    auth.jwks_cache.reset()
    yield fake
    auth.jwks_cache.reset()
    set_env(SUPABASE_URL=None)


def claims(**over):
    now = int(time.time())
    c = {"sub": str(USER), "aud": "authenticated", "iss": ISS, "exp": now + 600, "iat": now,
         "role": "authenticated", "email": "demo@example.com"}
    c.update(over)
    return {k: v for k, v in c.items() if v is not None}


def token(key=KEY, kid=KID, alg="ES256", **over):
    return jwt.encode(claims(**over), key, algorithm=alg, headers={"kid": kid})


def me(tok=None, header=None):
    headers = {"Authorization": header if header is not None else f"Bearer {tok}"} if (tok or header) else {}
    return TestClient(app, raise_server_exceptions=False).get("/api/v1/me", headers=headers)


def _b64(d):
    return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()


def test_valid_token():
    r = me(token())
    assert r.status_code == 200, r.text
    assert r.json() == {"user_id": str(USER), "email": "demo@example.com", "role": "authenticated"}


def test_bearer_scheme_case_insensitive():
    assert me(header=f"bearer {token()}").status_code == 200


@pytest.mark.parametrize("name,tok_fn", [
    ("expired", lambda: token(exp=int(time.time()) - 120)),
    ("wrong_aud", lambda: token(aud="anon")),
    ("wrong_iss", lambda: token(iss="https://evil.supabase.co/auth/v1")),
    ("missing_exp", lambda: token(exp=None)),
    ("missing_sub", lambda: token(sub=None)),
    ("non_uuid_sub", lambda: token(sub="admin")),
    ("anon_role", lambda: token(role="anon")),
    ("bad_signature", lambda: token(key=OTHER_KEY)),
    ("unknown_kid", lambda: token(kid="nope")),
    ("alg_none", lambda: _b64({"alg": "none", "kid": KID, "typ": "JWT"}) + "." + _b64(claims()) + "."),
    ("garbage", lambda: "not.a.jwt"),
])
def test_invalid_tokens_401(name, tok_fn):
    r = me(tok_fn())
    assert r.status_code == 401, (name, r.text)
    body = r.json()["error"]
    assert body["code"] == "unauthenticated" and r.headers["WWW-Authenticate"] == "Bearer"
    assert str(USER) not in r.text


def test_hs256_key_confusion_rejected():
    """Signing HS256 with the public key bytes as the HMAC secret must fail."""
    pub = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    header = {"alg": "HS256", "kid": KID, "typ": "JWT"}
    signing_input = (_b64(header) + "." + _b64(claims())).encode()
    h = hmac.HMAC(pub, hashes.SHA256())
    h.update(signing_input)
    sig = base64.urlsafe_b64encode(h.finalize()).rstrip(b"=").decode()
    assert me(signing_input.decode() + "." + sig).status_code == 401


def test_jwks_alg_mismatch_rejected(jwks):
    """A key published as RS256 cannot verify a token whose header says ES256."""
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    j = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(rsa_key.public_key()))
    j.update({"kid": "rsa-1", "alg": "RS256", "use": "sig"})
    jwks.keys.append(j)
    assert me(token(kid="rsa-1")).status_code == 401
    assert me(token(key=rsa_key, kid="rsa-1", alg="RS256")).status_code == 200  # declared RS256 key works


@pytest.mark.parametrize("header", ["", "Basic abc", "Bearer", "Bearer   "])
def test_missing_or_malformed_header(header):
    r = me(header=header) if header else me()
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"


def test_jwks_cached_and_refetched_for_new_kid(jwks, monkeypatch):
    assert me(token()).status_code == 200
    assert me(token()).status_code == 200
    assert jwks.fetches == 1  # cached
    # Key rotation: a new kid within 30 s is not refetched (abuse guard) ...
    jwks.keys.append(_jwk(OTHER_KEY, kid="kid-2"))
    assert me(token(key=OTHER_KEY, kid="kid-2")).status_code == 401
    # ... but is after the minimum interval.
    monkeypatch.setattr(auth, "JWKS_REFETCH_MIN_S", 0)
    assert me(token(key=OTHER_KEY, kid="kid-2")).status_code == 200
    assert jwks.fetches == 2


def test_jwks_unreachable_is_503(jwks):
    jwks.fail = True
    r = me(token())
    assert r.status_code == 503 and r.json()["error"]["code"] == "dependency_unavailable"


def test_auth_not_configured_is_503():
    set_env(SUPABASE_URL="")
    r = me(token())
    assert r.status_code == 503
