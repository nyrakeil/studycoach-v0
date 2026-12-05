# backend/tests/test_db_safety.py
"""D-045: destructive DB tests refuse anything that is not clearly a throwaway database."""
import pytest

from tests.db_safety import UnsafeTestDatabase, disposable_db_problem, require_disposable_db


@pytest.mark.parametrize("url", [
    "postgresql://postgres:ci-only-password@localhost:5432/studycoach_ci",     # CI
    "postgresql://postgres:devpass@127.0.0.1:55432/studycoach_test",           # local Docker
    "postgresql+psycopg://u:p@postgres:5432/test_db",
    None, "",
])
def test_accepted(url):
    assert disposable_db_problem(url) is None


@pytest.mark.parametrize("url,fragment", [
    ("postgresql://postgres.abc:pw@aws-0-eu-central-1.pooler.supabase.com:6543/postgres", "hosted"),
    ("postgresql://postgres:pw@db.abcdefgh.supabase.co:5432/postgres", "hosted"),
    ("postgresql://u:pw@dpg-xyz.oregon-postgres.render.com/studycoach_test", "hosted"),
    ("postgresql://u:pw@10.0.0.5:5432/studycoach_test", "host must be local"),
    ("postgresql://u:pw@127.0.0.1:5432/studycoach", "name must contain"),
    ("postgresql://u:pw@127.0.0.1:5432/postgres", "name must contain"),
    ("postgresql://u:pw@localhost:5432/circus", "name must contain"),
])
def test_refused_without_leaking_url(url, fragment):
    with pytest.raises(UnsafeTestDatabase) as e:
        require_disposable_db(url)
    assert fragment in str(e.value) and "pw" not in str(e.value)
