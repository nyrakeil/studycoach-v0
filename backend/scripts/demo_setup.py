# Owner: A (Phase 5: reproducible local demo)
"""
Prepare a LOCAL database for the StudyCoach demo, and optionally run the central demo from the CLI.

    python scripts/demo_setup.py --user-id <supabase-user-uuid>                 # migrate, taxonomy, ingest PDFs
    python scripts/demo_setup.py --user-id <uuid> --skip-ingest --run-recurrence-demo   # live LLM calls

Steps (each idempotent):
1. `alembic upgrade head` on the local DB.
2. Load the reviewed `llm` taxonomy (concepts, prerequisites, misconceptions).
3. Ingest every PDF in backend/eval/private/pdfs/ (gitignored, D-016) for the demo user, through
   B's real ingestion pipeline (screening, chunking, embeddings). Already-ingested files are skipped.
4. --run-recurrence-demo (optional, LIVE LLM): sends the same wrong answer twice through the real
   learn path (idempotency claim -> run_learn with the real services, exactly what POST /api/v1/learn
   runs). The first run is a first occurrence (expected: explain_and_check); the second run sees the
   persisted observation (expected: targeted_contrast). Nothing is hardcoded: the interventions come
   from the deterministic policy and the stored memory, and the output says what actually happened.
   These runs are SEEDED history for the demo user: their attempt and trace IDs are printed and
   written to eval/private/demo_seed.json (gitignored), and traces carry request_id "demo-seed".

Safety: refuses unless DATABASE_URL points at localhost and ENVIRONMENT is not production.
The database URL and API keys are never printed.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

PDF_DIR = BACKEND / "eval" / "private" / "pdfs"
SEED_FILE = BACKEND / "eval" / "private" / "demo_seed.json"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

DEMO_QUESTION = "Why are the attention scores QK^T divided by sqrt(d_k) in scaled dot-product attention?"
DEMO_WRONG_ANSWER = "It is only there to make attention faster to compute, by making the numbers smaller."


def local_db_problem(database_url: str, environment: str) -> str | None:
    if (environment or "").lower() == "production":
        return "ENVIRONMENT=production: the demo setup only runs against a local development database"
    try:
        host = urlparse(database_url.replace("postgresql+psycopg://", "postgresql://")).hostname
    except ValueError:
        host = None
    if host not in LOCAL_HOSTS:
        return "DATABASE_URL is not a local database (localhost / 127.0.0.1): refusing"
    return None


def migrate() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True)


def load_taxonomy(course: str) -> None:
    from scripts import load_taxonomy as lt
    if lt.main(["--course", course]) != 0:
        raise SystemExit("taxonomy load failed")


def ingest(user_id: uuid.UUID, course: str, pdf_dir: pathlib.Path) -> None:
    from app.database import SessionLocal
    from app.knowledge import ingestion

    pdfs = sorted(pdf_dir.glob("*.pdf"))
    if not pdfs:
        print(f"no PDFs in {pdf_dir.relative_to(BACKEND)}: upload them in the Knowledge page instead")
        return
    for p in pdfs:
        with SessionLocal() as db:
            try:
                acc = ingestion.accept_upload(db, user_id=user_id, course_id=course, filename=p.name,
                                              data=p.read_bytes())
            except ingestion.UploadRejected as e:
                print(f"  {p.name}: rejected ({e.code}: {e.message})")
                continue
            if not acc.created:
                print(f"  {p.name}: already ingested ({acc.document.status})")
                continue
            doc_id, data = acc.document.id, acc.data
        print(f"  {p.name}: ingesting…", flush=True)
        ingestion.run_ingestion_task(doc_id, user_id, data)
        with SessionLocal() as db:
            print(f"  {p.name}: {ingestion.get_document(db, user_id=user_id, document_id=doc_id).status}")


def learn_once(user_id: uuid.UUID, course: str, question: str, answer: str):
    """Exactly the endpoint's path minus HTTP: claim an idempotency key, then run_learn with the real services."""
    from app.api.v1.learn import build_services
    from app.contracts.orchestration import LearnRequest
    from app.database import SessionLocal
    from app.intelligence import idempotency as idem
    from app.intelligence.orchestrator import run_learn

    req = LearnRequest(course_id=course, question=question, student_answer=answer)
    db = SessionLocal()
    db.expire_on_commit = False
    try:
        aid = idem.claim(db, user_id=user_id, key=uuid.uuid4(), req_hash=idem.request_hash(req.model_dump(mode="json")),
                         course_id=course, question=question, answer=answer)
        svc = build_services(db, attempt_id=aid, token=1, request_id="demo-seed")
        return aid, run_learn(db, user_id=user_id, req=req, svc=svc)
    finally:
        db.close()


def recurrence_demo(user_id: uuid.UUID, course: str) -> None:
    print("\nSEEDED demo history (live LLM): the same wrong answer, twice")
    seeded = []
    for n in (1, 2):
        aid, out = learn_once(user_id, course, DEMO_QUESTION, DEMO_WRONG_ANSWER)
        d = out.diagnosis
        print(f"  run {n}: status={out.status} grounding={out.grounding.status} diagnosis={d.status} "
              f"misconception={d.misconception_id} count={out.learner_context.misconception_count} "
              f"-> intervention={out.intervention.type}")
        print(f"         trace {out.trace_id}")
        seeded.append({"run": n, "attempt_id": str(aid), "trace_id": str(out.trace_id), "status": out.status,
                       "diagnosis": d.status, "intervention": out.intervention.type})
    SEED_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEED_FILE.write_text(json.dumps({"label": "seeded demo history (not a real student)", "user_id": str(user_id),
                                     "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                     "runs": seeded}, indent=2), encoding="utf-8")
    print(f"  recorded in {SEED_FILE.relative_to(BACKEND)}")
    if [s["intervention"] for s in seeded] != ["explain_and_check", "targeted_contrast"]:
        print("  note: not the first-occurrence/recurrence pair. Check the diagnosis above (a low-confidence or "
              "ungrounded result is deliberately not recorded) and the user's earlier history.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Prepare a local demo database (never production).")
    ap.add_argument("--user-id", type=uuid.UUID, required=True, help="Supabase user id of the demo account")
    ap.add_argument("--course", default="llm")
    ap.add_argument("--pdf-dir", type=pathlib.Path, default=PDF_DIR)
    ap.add_argument("--skip-migrate", action="store_true")
    ap.add_argument("--skip-ingest", action="store_true")
    ap.add_argument("--run-recurrence-demo", action="store_true", help="LIVE LLM: seed the two-run recurrence demo")
    a = ap.parse_args(argv)

    from app.config import get_settings
    s = get_settings()
    problem = local_db_problem(s.database_url, s.environment)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    if not a.skip_migrate:
        print("1. migrations")
        migrate()
    print("2. taxonomy")
    load_taxonomy(a.course)
    if not a.skip_ingest:
        print("3. course PDFs")
        ingest(a.user_id, a.course, a.pdf_dir)
    if a.run_recurrence_demo:
        recurrence_demo(a.user_id, a.course)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
