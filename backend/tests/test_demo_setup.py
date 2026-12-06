# backend/tests/test_demo_setup.py
"""The demo setup script refuses anything but a local, non-production database."""
from scripts import demo_setup as ds


def test_local_db_guard():
    assert ds.local_db_problem("postgresql://u:p@127.0.0.1:55432/studycoach", "development") is None
    assert ds.local_db_problem("postgresql+psycopg://u:p@localhost/x", "") is None
    assert "not a local" in ds.local_db_problem("postgresql://u:p@db.abc.supabase.co:5432/postgres", "development")
    assert "not a local" in ds.local_db_problem("postgresql://u:p@aws-0-eu.pooler.supabase.com/postgres", "dev")
    assert "production" in ds.local_db_problem("postgresql://u:p@127.0.0.1/x", "production")
    assert "not a local" in ds.local_db_problem("not a url", "development")


def test_main_refuses_remote_db_before_doing_anything(monkeypatch, capsys):
    from types import SimpleNamespace

    import app.config
    monkeypatch.setattr(app.config, "get_settings",
                        lambda: SimpleNamespace(database_url="postgresql://u:p@db.x.supabase.co/postgres",
                                                environment="development"))
    monkeypatch.setattr(ds, "migrate", lambda: (_ for _ in ()).throw(AssertionError("must not migrate")))
    assert ds.main(["--user-id", "00000000-0000-4000-8000-000000000001"]) == 2
    err = capsys.readouterr().err
    assert "refusing" in err and "supabase.co" not in err   # the URL is never printed
