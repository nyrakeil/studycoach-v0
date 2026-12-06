# Owner: A
"""
Production configuration checks (M7, D-042). Run at startup when ENVIRONMENT is
"production" or "prod"; any problem stops the process with a list of setting
NAMES (never values), so a misconfigured deploy fails instead of serving.

Render keeps the previous deploy live when a new one fails to start, so a
failing check does not take production down.
"""
from __future__ import annotations

import re
from typing import Any, Optional

PRODUCTION_ENVS = {"production", "prod"}
_SUPABASE_URL = re.compile(r"^https://[a-z0-9-]+\.supabase\.co/?$")
_LOCAL = re.compile(r"^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(:\d+)?$")
# Origins a preview regex must never admit.
_FOREIGN_ORIGINS = [
    "https://evil.example.com", "https://attacker.vercel.app", "https://studycoach-v0.vercel.app.evil.com",
    "http://studycoach-v0.vercel.app", "null",
]


def is_production(settings: Any) -> bool:
    return (getattr(settings, "environment", "") or "").strip().lower() in PRODUCTION_ENVS


def production_problems(settings: Any) -> list[str]:
    problems: list[str] = []
    if not _SUPABASE_URL.match((settings.supabase_url or "").strip()):
        problems.append("SUPABASE_URL must be https://<project-ref>.supabase.co")
    if (settings.supabase_jwt_audience or "") != "authenticated":
        problems.append("SUPABASE_JWT_AUDIENCE must be 'authenticated'")
    origins = settings.cors_origins()
    if not origins:
        problems.append("CORS_ALLOWED_ORIGINS is empty")
    for o in origins:
        if o == "*" or not o.startswith("https://") or _LOCAL.match(o):
            problems.append("CORS_ALLOWED_ORIGINS may only list https:// production origins (no '*', no localhost)")
            break
    rx = (settings.cors_allowed_origin_regex or "").strip()
    if rx:
        try:
            compiled = re.compile(rx)
        except re.error:
            problems.append("CORS_ALLOWED_ORIGIN_REGEX is not a valid regular expression")
        else:
            if not (rx.startswith("^https://") and rx.endswith("$")):
                problems.append("CORS_ALLOWED_ORIGIN_REGEX must be anchored: ^https://...$")
            elif any(compiled.fullmatch(o) for o in _FOREIGN_ORIGINS):
                problems.append("CORS_ALLOWED_ORIGIN_REGEX admits foreign origins; scope it to this project's previews")
    if not (settings.anthropic_api_key or "").strip():
        problems.append("ANTHROPIC_API_KEY is not set")
    if "placeholder" in (settings.database_url or ""):
        problems.append("DATABASE_URL is a placeholder")
    return problems


def check_production_config(settings: Any) -> None:
    if not is_production(settings):
        return
    problems = production_problems(settings)
    if problems:
        raise RuntimeError("Refusing to start: production configuration problems: " + "; ".join(problems))


# ---- Alembic guard (migrations/env.py) ---------------------------------------------------
# Hosts that are never a disposable/dev database for this project. Matching is on the URL
# text only; the URL is never printed.
_HOSTED_DB = re.compile(r"supabase\.(co|com)|pooler\.|render\.com|neon\.tech|rds\.amazonaws", re.I)


def migration_guard_problem(*, environment: str, url: str, command: str, confirmed: bool) -> Optional[str]:
    """Why an online Alembic command must not run, or None.

    Refused unless ALEMBIC_CONFIRM_PRODUCTION=yes: ENVIRONMENT is production/prod (same set as the
    startup gate), or the database URL points at a hosted provider (e.g. a local .env that still
    holds the production Supabase URL while ENVIRONMENT=development). `stamp` stays allowed: it
    only writes alembic_version and is step one of the approved production path (S-047)."""
    if confirmed or command == "stamp":
        return None
    if (environment or "").strip().lower() in PRODUCTION_ENVS:
        return "ENVIRONMENT is production"
    if _HOSTED_DB.search(url or ""):
        return "the database URL points at a hosted database"
    return None
