# backend/migrations/env.py (A-009, D-006). Shared file; owner A.
"""
URL precedence: `sqlalchemy.url` set programmatically (tests) > DATABASE_URL (app settings).
The URL is never printed.

Production guard: with ENVIRONMENT=production, only `alembic stamp` and offline
`--sql` rendering are allowed unless ALEMBIC_CONFIRM_PRODUCTION=yes is set.
Production schema changes need explicit human approval (DATABASE_SCHEMA §6).
"""
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

# Model metadata for future autogenerate comparisons. Revisions are written by hand.
target_metadata = None


def _url() -> str:
    from app.database import sqlalchemy_url

    explicit = config.get_main_option("sqlalchemy.url")
    if explicit:
        return sqlalchemy_url(explicit)
    from app.config import get_settings

    return sqlalchemy_url(get_settings().database_url)


def _guard_production() -> None:
    from app.config import get_settings

    if get_settings().environment.lower() != "production":
        return
    if os.environ.get("ALEMBIC_CONFIRM_PRODUCTION") == "yes":
        return
    cmd = getattr(config.cmd_opts, "cmd", None)
    name = getattr(cmd[0], "__name__", "") if isinstance(cmd, tuple) and cmd else ""
    if name == "stamp":
        return
    raise SystemExit(
        "Refusing to migrate a production database (ENVIRONMENT=production). "
        "Back up first and get approval; then set ALEMBIC_CONFIRM_PRODUCTION=yes."
    )


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True,
                      dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    _guard_production()
    engine = create_engine(_url(), poolclass=pool.NullPool, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
