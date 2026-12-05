# backend/tests/core/test_jwks_cache.py
"""M1 (D-041): JWKS cache backoff, stale keys, single flight, key filtering."""
import json
import threading
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app.core.auth import JWKSCache, JWKS_FAIL_BACKOFF_S, JWKS_STALE_MAX_S, JWKS_TTL_S
from app.core.errors import APIError

URL = "https://x.supabase.co/auth/v1/.well-known/jwks.json"
EC_KEY = ec.generate_private_key(ec.SECP256R1())


def ec_jwk(kid="k1", **over):
    j = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(EC_KEY.public_key()))
    j.update({"kid": kid, "alg": "ES256"})
    j.update(over)
    return {k: v for k, v in j.items() if v is not None}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Fetcher:
    def __init__(self, keys=None, fail=False, delay=0.0):
        self.keys, self.fail, self.delay, self.calls = keys if keys is not None else [ec_jwk()], fail, delay, 0
        self.lock = threading.Lock()

    def __call__(self, url):
        with self.lock:
            self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise httpx.ConnectError("down")
        return {"keys": self.keys}


def test_failure_backs_off_instead_of_refetching_per_request():
    clock, f = Clock(), Fetcher(fail=True)
    c = JWKSCache(clock=clock, fetcher=f)
    for _ in range(5):
        with pytest.raises(APIError) as e:
            c.get("k1", URL)
        assert e.value.status == 503
    assert f.calls == 1
    clock.t += JWKS_FAIL_BACKOFF_S + 1
    with pytest.raises(APIError):
        c.get("k1", URL)
    assert f.calls == 2


def test_empty_keyset_is_503_and_backs_off():
    clock, f = Clock(), Fetcher(keys=[])
    c = JWKSCache(clock=clock, fetcher=f)
    for _ in range(3):
        with pytest.raises(APIError) as e:
            c.get("k1", URL)
        assert e.value.status == 503
    assert f.calls == 1


def test_unknown_kid_with_keys_is_none_not_503_and_refetch_is_bounded():
    clock, f = Clock(), Fetcher()
    c = JWKSCache(clock=clock, fetcher=f)
    assert c.get("k1", URL) is not None
    for _ in range(10):
        assert c.get("attacker-kid", URL) is None
    assert f.calls == 1  # within JWKS_REFETCH_MIN_S
    clock.t += 31
    assert c.get("attacker-kid", URL) is None and f.calls == 2


def test_stale_keys_survive_failed_refresh_then_expire():
    clock, f = Clock(), Fetcher()
    c = JWKSCache(clock=clock, fetcher=f)
    assert c.get("k1", URL) is not None
    f.fail = True
    clock.t += JWKS_TTL_S + 1
    assert c.get("k1", URL) is not None  # refresh failed, last good key still used
    clock.t = 1000.0 + JWKS_STALE_MAX_S + 1
    with pytest.raises(APIError):
        c.get("k1", URL)


def test_single_flight_under_concurrency():
    f = Fetcher(delay=0.2)
    c = JWKSCache(fetcher=f)
    results, errors = [], []

    def worker():
        try:
            results.append(c.get("k1", URL))
        except Exception as e:  # pragma: no cover - reported below
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and f.calls == 1 and all(r is not None for r in results)


def test_key_filtering():
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rsa_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(rsa_key.public_key()))
    keys = [
        ec_jwk("no-alg", alg=None),                   # alg inferred from kty/crv -> ES256
        ec_jwk("enc", use="enc"),                     # encryption key: ignored
        ec_jwk("hs", alg="HS256"),                    # never accepted
        ec_jwk("noverify", key_ops=["sign"]),         # not for verification
        {**rsa_jwk, "kid": "rsa-no-alg"},             # RSA without alg -> RS256
        "garbage",
    ]
    c = JWKSCache(fetcher=Fetcher(keys=keys))
    assert c.get("no-alg", URL).algorithm_name == "ES256"
    assert c.get("rsa-no-alg", URL).algorithm_name == "RS256"
    assert c.get("enc", URL) is None and c.get("hs", URL) is None and c.get("noverify", URL) is None


def test_unexpected_error_resets_fetching_flag():
    def boom(url):
        raise RuntimeError("bug")
    c = JWKSCache(fetcher=boom)
    with pytest.raises(RuntimeError):
        c.get("k1", URL)
    assert c._fetching is False
