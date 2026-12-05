# backend/tests/db_safety.py  (Owner: A; B's DB fixtures call it too after the merge)
"""
Guard for tests that create, drop or downgrade schema (D-045).

`TEST_DATABASE_URL` is accepted only if it clearly points at a throwaway database:
- host is local (localhost, 127.0.0.1, ::1) or the CI service name `postgres`;
- the database name contains "test" or "ci";
- the URL does not mention a hosted provider (Supabase, Render, Neon, AWS RDS, pooler).
Anything else stops the whole test run before a single statement is sent.
The URL itself is never printed (it may contain a password).
"""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlsplit

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres"}
HOSTED = re.compile(r"supabase|render\.com|neon\.tech|rds\.amazonaws|pooler|azure|gcp|cloudsql", re.I)


class UnsafeTestDatabase(RuntimeError):
    pass


def disposable_db_problem(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    try:
        parts = urlsplit(url.replace("postgresql+psycopg://", "postgresql://", 1))
        host, name = (parts.hostname or "").lower(), parts.path.lstrip("/").lower()
    except ValueError:
        return "TEST_DATABASE_URL is not a valid URL"
    if HOSTED.search(url):
        return "TEST_DATABASE_URL points at a hosted database provider"
    if host not in LOCAL_HOSTS:
        return "TEST_DATABASE_URL host must be local (localhost/127.0.0.1/::1) or the CI service 'postgres'"
    if not re.search(r"test|(^|_)ci($|_)", name):
        return "TEST_DATABASE_URL database name must contain 'test' or 'ci'"
    return None


def require_disposable_db(url: Optional[str]) -> None:
    problem = disposable_db_problem(url)
    if problem:
        raise UnsafeTestDatabase(f"Refusing to run destructive DB tests: {problem}")
