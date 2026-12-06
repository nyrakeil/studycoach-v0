# Owner: B
"""eval.bench.retrieval_compare refuses anything but a local throwaway DB (offline)."""
import pytest

from eval.bench import retrieval_compare as rc

OK = "postgresql://postgres:pw@127.0.0.1:55433/postgres"


@pytest.fixture
def bench_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BENCH_ENABLE", "1")
    monkeypatch.setenv("ENVIRONMENT", "bench")
    return tmp_path


def test_local_throwaway_db_is_accepted(bench_env):
    rc.guard(OK)


@pytest.mark.parametrize("url", [
    "postgresql://postgres:pw@127.0.0.1:54322/postgres",   # another project's DB
    "postgresql://postgres:pw@127.0.0.1:54332/studycoach",  # the dev DB
    "postgresql://postgres:pw@db.example.supabase.co:5432/postgres",
    "",
])
def test_other_databases_are_refused(bench_env, url):
    with pytest.raises(SystemExit, match="refusing"):
        rc.guard(url)


def test_needs_bench_enable_and_not_production(bench_env, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(SystemExit, match="production"):
        rc.guard(OK)
    monkeypatch.delenv("BENCH_ENABLE")
    with pytest.raises(SystemExit, match="BENCH_ENABLE"):
        rc.guard(OK)


def test_refuses_to_run_next_to_a_dotenv(bench_env):
    (bench_env / ".env").write_text("X=1", encoding="utf-8")
    with pytest.raises(SystemExit, match=".env"):
        rc.guard(OK)
