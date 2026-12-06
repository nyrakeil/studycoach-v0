# Owner: B
"""Ingestion hardening for the 512 MB / 0.1 CPU instance (INTEGRATION_PLAN §8.2, D-038).

- page cap 100 on the free tier;
- heartbeat per embedding group, so the stale check never expires a live ingest;
- conditional final write (no failed -> ready flip) and conditional failure writes;
- chunks inserted in batches inside the one final transaction;
- PDF bytes dropped after extraction;
- one ingestion at a time per process; queued ones heartbeat while they wait.

DB tests need TEST_DATABASE_URL (disposable Postgres); the slot tests run offline.
Fixture PDFs are generated (eval/synthetic_pdf.py), never course material."""
import math
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.sql.dml import Insert

from app.config import get_settings
from app.db.models_knowledge import Course, Document, DocumentChunk
from app.knowledge import ingestion
from app.knowledge.embeddings import EmbeddingUnavailable, HashEmbedder
from eval.synthetic_pdf import make_pdf, make_pdf_from_pages
from tests.conftest import set_env

COURSE = "tharden"
EMB = HashEmbedder()
TEXT = ("Scaled dot-product attention divides the dot products of queries and keys by the square root of the key "
        "dimension so the softmax does not saturate. ")


@pytest.fixture
def db(db_session, b_pending_schema):
    db_session.add(Course(id=COURSE, title="t"))
    db_session.flush()
    return db_session


def pdf(pages=4):
    return make_pdf_from_pages([TEXT * 12 for _ in range(pages)])


def accepted(db, user, data):
    acc = ingestion.accept_upload(db, user_id=user, course_id=COURSE, filename="a.pdf", data=data)
    assert acc.created
    return acc.document.id


def doc_row(db, doc_id):
    db.expire_all()
    return db.get(Document, doc_id)


def n_chunks(db, doc_id):
    return db.scalar(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == doc_id))


def age(db, doc_id, minutes=30):
    db.execute(update(Document).where(Document.id == doc_id)
               .values(updated_at=datetime.now(timezone.utc) - timedelta(minutes=minutes)))
    db.commit()


class Embedder:
    """HashEmbedder plus a hook called before each embedding group (index = group number)."""
    model_id, dim = EMB.model_id, EMB.dim

    def __init__(self, hook=None):
        self.hook, self.groups = hook, 0

    def embed_documents(self, texts):
        i, self.groups = self.groups, self.groups + 1
        if self.hook:
            self.hook(i)
        return EMB.embed_documents(texts)


# ---- page cap -------------------------------------------------------------------------------

def test_free_tier_page_cap_is_100(db):
    set_env(MAX_PDF_PAGES=None)
    assert get_settings().max_pdf_pages == 100
    with pytest.raises(ingestion.UploadRejected) as e:
        ingestion.accept_upload(db, user_id=uuid.uuid4(), course_id=COURSE, filename="big.pdf", data=make_pdf(101, 5))
    assert (e.value.status, e.value.code) == (413, "payload_too_large")
    assert accepted(db, uuid.uuid4(), make_pdf(100, 5))


# ---- heartbeat vs stale expiry ----------------------------------------------------------------

def test_live_ingest_heartbeats_so_stale_check_never_expires_it(db, monkeypatch):
    monkeypatch.setattr(ingestion, "HEARTBEAT_CHUNKS", 1)  # one chunk per embedding group
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf())
    expired = []

    def hook(i):
        if i == 0:
            age(db, doc_id)  # simulate a first group that took 30 minutes
        else:
            expired.append(ingestion.expire_stale(db, user))  # a list/get request arrives mid-ingest

    emb = Embedder(hook)
    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=pdf(), embedder=emb) == "ready"
    assert emb.groups >= 2 and expired and set(expired) == {0}
    row = doc_row(db, doc_id)
    assert row.status == "ready" and row.error_code is None and n_chunks(db, doc_id) == emb.groups


def test_without_heartbeat_an_aged_processing_document_still_expires(db):
    """Control: the stale check still works for an ingest that is really gone (e.g. after a restart)."""
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf(1))
    age(db, doc_id)
    assert ingestion.expire_stale(db, user) == 1
    assert (doc_row(db, doc_id).status, doc_row(db, doc_id).error_code) == ("failed", "ingestion_interrupted")


def test_heartbeat_only_touches_processing_documents_of_the_owner(db):
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf(1))
    assert ingestion.heartbeat(db, doc_id, user) is True
    assert ingestion.heartbeat(db, doc_id, uuid.uuid4()) is False  # someone else's id: no match
    db.execute(update(Document).where(Document.id == doc_id).values(status="failed"))
    db.commit()
    assert ingestion.heartbeat(db, doc_id, user) is False


# ---- conditional writes: the failed -> ready race ----------------------------------------------

def test_expired_mid_ingest_stops_and_never_flips_to_ready(db, monkeypatch):
    monkeypatch.setattr(ingestion, "HEARTBEAT_CHUNKS", 1)
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf())

    def hook(i):
        if i == 0:  # another request expired it while group 0 was embedding
            age(db, doc_id)
            assert ingestion.expire_stale(db, user) == 1

    emb = Embedder(hook)
    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=pdf(), embedder=emb) == "failed"
    assert emb.groups == 1  # stopped after the first heartbeat failed: no wasted CPU
    row = doc_row(db, doc_id)
    assert (row.status, row.error_code) == ("failed", "ingestion_interrupted") and n_chunks(db, doc_id) == 0


def test_expiry_between_last_heartbeat_and_final_write_wins(db, monkeypatch):
    """The race the plan names: expiry lands after the last heartbeat; the conditional UPDATE
    finds no 'processing' row, the chunk inserts are rolled back and the document stays failed."""
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf())
    real = ingestion.heartbeat
    calls = []

    def heartbeat_then_expire(d, document_id, user_id):
        ok = real(d, document_id, user_id)
        calls.append(ok)
        if len(calls) == 2:  # 1 = start, 2 = after the only embedding group (16 chunks > this PDF)
            d.execute(update(Document).where(Document.id == document_id)
                      .values(status="failed", error_code="ingestion_interrupted"))
            d.commit()
        return ok

    monkeypatch.setattr(ingestion, "heartbeat", heartbeat_then_expire)
    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=pdf(), embedder=Embedder()) == "failed"
    assert calls == [True, True]
    row = doc_row(db, doc_id)
    assert (row.status, row.error_code) == ("failed", "ingestion_interrupted") and n_chunks(db, doc_id) == 0


def test_deleted_mid_ingest_stops_with_missing(db):
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf())

    def hook(i):
        db.execute(delete(Document).where(Document.id == doc_id))
        db.commit()

    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=pdf(), embedder=Embedder(hook)) \
        == "missing"
    assert n_chunks(db, doc_id) == 0


def test_failure_write_does_not_overwrite_an_expiry(db):
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf())

    def hook(i):
        db.execute(update(Document).where(Document.id == doc_id)
                   .values(status="failed", error_code="ingestion_interrupted"))
        db.commit()
        raise EmbeddingUnavailable("down")

    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=pdf(), embedder=Embedder(hook)) \
        == "failed"
    assert doc_row(db, doc_id).error_code == "ingestion_interrupted"  # not replaced by embedding_failed


def test_queued_document_already_expired_is_not_ingested(db):
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf(1))
    db.execute(update(Document).where(Document.id == doc_id).values(status="failed", error_code="ingestion_interrupted"))
    db.commit()
    emb = Embedder()
    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=pdf(1), embedder=emb) == "failed"
    assert emb.groups == 0


# ---- batched inserts in one transaction ---------------------------------------------------------

def _count_chunk_inserts(db, monkeypatch, fail_on=None):
    real = db.execute
    seen = []

    def spy(stmt, *a, **kw):
        if isinstance(stmt, Insert) and stmt.table.name == "document_chunks":
            seen.append(len(a[0]) if a else 0)
            if fail_on is not None and len(seen) == fail_on:
                raise RuntimeError("simulated DB failure on a later batch")
        return real(stmt, *a, **kw)

    monkeypatch.setattr(db, "execute", spy)
    return seen


def test_chunks_are_inserted_in_batches(db, monkeypatch):
    monkeypatch.setattr(ingestion, "INSERT_BATCH", 2)
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf(6))
    seen = _count_chunk_inserts(db, monkeypatch)
    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=pdf(6), embedder=Embedder()) == "ready"
    total = n_chunks(db, doc_id)
    assert total >= 3 and sum(seen) == total and len(seen) == math.ceil(total / 2) and max(seen) <= 2


def test_a_failing_later_batch_rolls_back_the_earlier_ones(db, monkeypatch):
    monkeypatch.setattr(ingestion, "INSERT_BATCH", 2)
    user = uuid.uuid4()
    doc_id = accepted(db, user, pdf(6))
    _count_chunk_inserts(db, monkeypatch, fail_on=2)
    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=pdf(6), embedder=Embedder()) == "failed"
    monkeypatch.undo()
    row = doc_row(db, doc_id)
    assert (row.status, row.error_code) == ("failed", "storage_failed") and n_chunks(db, doc_id) == 0


# ---- PDF bytes dropped after extraction ---------------------------------------------------------

def test_pdf_bytes_are_released_before_embedding(db):
    user = uuid.uuid4()
    data = pdf()
    doc_id = accepted(db, user, data)
    payload = ingestion.PdfPayload.spool(data)
    del data
    seen = []
    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=payload,
                                     embedder=Embedder(lambda i: seen.append(payload.consumed))) == "ready"
    assert seen and all(seen)


def test_pdf_payload_hands_over_once():
    p = ingestion.PdfPayload.spool(b"%PDF-1.4")
    path = p.path
    assert not p.consumed and p.take() == b"%PDF-1.4" and p.consumed and not path.exists()
    with pytest.raises(RuntimeError):
        p.take()


# ---- one ingestion at a time (offline) ----------------------------------------------------------

@pytest.fixture
def free_slot():
    assert ingestion._INGEST_SLOT.acquire(blocking=False), "slot must be free before the test"
    ingestion._INGEST_SLOT.release()
    yield ingestion._INGEST_SLOT
    assert ingestion._INGEST_SLOT.acquire(blocking=False), "slot leaked"
    ingestion._INGEST_SLOT.release()


def test_queued_ingestion_heartbeats_while_waiting(free_slot):
    beats, got = [], []
    free_slot.acquire()
    t = threading.Thread(target=lambda: got.append(ingestion.acquire_ingest_slot(lambda: beats.append(1) or True,
                                                                                 poll_s=0.01)))
    t.start()
    time.sleep(0.15)
    assert not got and len(beats) >= 3  # still waiting, still 'processing', still heartbeating
    free_slot.release()
    t.join(2)
    assert got == [True]
    free_slot.release()  # the waiter's slot


def test_queued_ingestion_gives_up_when_document_left_processing(free_slot):
    free_slot.acquire()
    try:
        assert ingestion.acquire_ingest_slot(lambda: False, poll_s=0.01) is False
    finally:
        free_slot.release()


class FakeSession:
    def close(self):
        pass


def test_only_one_ingestion_runs_at_a_time(free_slot, monkeypatch):
    import app.database
    import app.knowledge.embeddings as embeddings

    monkeypatch.setattr(app.database, "SessionLocal", FakeSession)
    monkeypatch.setattr(embeddings, "get_embedder", lambda: EMB)
    monkeypatch.setattr(ingestion, "heartbeat", lambda d, doc, user: True)
    monkeypatch.setattr(ingestion, "QUEUE_HEARTBEAT_S", 0.01)
    lock, state = threading.Lock(), {"active": 0, "max": 0, "done": 0}

    def fake_ingest(db, *, document_id, user_id, data, embedder):
        with lock:
            state["active"] += 1
            state["max"] = max(state["max"], state["active"])
        time.sleep(0.05)
        with lock:
            state["active"] -= 1
            state["done"] += 1
        return "ready"

    monkeypatch.setattr(ingestion, "ingest_document", fake_ingest)
    threads = [threading.Thread(target=ingestion.run_ingestion_task, args=(uuid.uuid4(), uuid.uuid4(), b"x"))
               for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert state == {"active": 0, "max": 1, "done": 3}


def test_queued_task_skips_ingest_when_document_was_deleted(free_slot, monkeypatch):
    import app.database

    monkeypatch.setattr(app.database, "SessionLocal", FakeSession)
    monkeypatch.setattr(ingestion, "heartbeat", lambda d, doc, user: False)
    monkeypatch.setattr(ingestion, "QUEUE_HEARTBEAT_S", 0.01)
    monkeypatch.setattr(ingestion, "ingest_document", lambda *a, **k: pytest.fail("must not ingest"))
    free_slot.acquire()
    try:
        ingestion.run_ingestion_task(uuid.uuid4(), uuid.uuid4(), b"x")  # returns after the first poll
    finally:
        free_slot.release()


def test_slot_is_released_when_ingest_raises(free_slot, monkeypatch):
    import app.database
    import app.knowledge.embeddings as embeddings

    monkeypatch.setattr(app.database, "SessionLocal", FakeSession)
    monkeypatch.setattr(embeddings, "get_embedder", lambda: EMB)

    def boom(*a, **k):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(ingestion, "ingest_document", boom)
    with pytest.raises(RuntimeError):
        ingestion.run_ingestion_task(uuid.uuid4(), uuid.uuid4(), b"x")
    # free_slot's teardown asserts the slot is free again


# ---- queued uploads wait on disk; queue cap (D-038 amendment) ---------------------------------

@pytest.fixture
def queue(monkeypatch, tmp_path):
    monkeypatch.setattr(ingestion, "spool_dir", lambda: tmp_path)
    monkeypatch.setenv("MAX_QUEUED_INGESTIONS", "2")
    get_settings.cache_clear()
    ingestion.INGEST_QUEUE.reset()
    yield ingestion.INGEST_QUEUE
    ingestion.INGEST_QUEUE.reset()
    get_settings.cache_clear()


def test_spooled_payload_keeps_no_bytes_in_memory(queue, tmp_path):
    p = ingestion.PdfPayload.spool(b"%PDF-1.4 body")
    assert p.__slots__ == ("path",) and p.path.parent == tmp_path and p.path.read_bytes() == b"%PDF-1.4 body"
    p.discard()
    assert p.consumed and list(tmp_path.iterdir()) == []
    p.discard()  # idempotent


@pytest.mark.skipif(__import__("os").name == "nt", reason="POSIX permissions")
def test_spool_file_is_private(queue):
    p = ingestion.PdfPayload.spool(b"x")
    assert p.path.stat().st_mode & 0o777 == 0o600
    p.discard()


def test_spool_failure_leaves_no_file(queue, tmp_path, monkeypatch):
    import os as _os

    def broken_fdopen(fd, mode):
        _os.close(fd)
        raise OSError("disk full")
    monkeypatch.setattr(ingestion.os, "fdopen", broken_fdopen)
    with pytest.raises(OSError):
        ingestion.PdfPayload.spool(b"x")
    assert list(tmp_path.iterdir()) == []


def test_sweep_removes_only_stale_spool_files(queue, tmp_path):
    import os as _os

    old, new = ingestion.PdfPayload.spool(b"old"), ingestion.PdfPayload.spool(b"new")
    t = time.time() - ingestion.SPOOL_MAX_AGE_S - 60
    _os.utime(old.path, (t, t))
    assert ingestion.sweep_spool() == 1
    assert not old.path.exists() and new.path.exists()
    new.discard()


def test_queue_allows_one_running_plus_two_waiting(queue):
    held = [queue.reserve() for _ in range(3)]
    with pytest.raises(ingestion.QueueFull):
        queue.reserve()
    held[0].release()
    held[0].release()  # idempotent: frees one place only
    assert len(queue) == 2
    held.append(queue.reserve())
    with pytest.raises(ingestion.QueueFull):
        queue.reserve()
    for r in held:
        r.release()
    assert len(queue) == 0


def test_queue_cap_is_configurable(queue, monkeypatch):
    monkeypatch.setenv("MAX_QUEUED_INGESTIONS", "0")
    get_settings.cache_clear()
    r = queue.reserve()
    with pytest.raises(ingestion.QueueFull):
        queue.reserve()
    r.release()


def test_queue_reservations_are_thread_safe(queue):
    got, lock = [], threading.Lock()

    def grab():
        try:
            r = queue.reserve()
            with lock:
                got.append(r)
        except ingestion.QueueFull:
            pass
    ts = [threading.Thread(target=grab) for _ in range(16)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(5)
    assert len(got) == 3 and len(queue) == 3


def _task_env(monkeypatch, ingest):
    import app.database
    import app.knowledge.embeddings as embeddings

    monkeypatch.setattr(app.database, "SessionLocal", FakeSession)
    monkeypatch.setattr(embeddings, "get_embedder", lambda: EMB)
    monkeypatch.setattr(ingestion, "ingest_document", ingest)


def test_task_reads_spool_once_then_deletes_it_and_frees_its_place(queue, free_slot, tmp_path, monkeypatch):
    seen = []
    _task_env(monkeypatch, lambda db, *, data, **k: seen.append(data.take()) or "ready")
    r, p = queue.reserve(), ingestion.PdfPayload.spool(b"%PDF-1.4")
    ingestion.run_ingestion_task(uuid.uuid4(), uuid.uuid4(), p, r)
    assert seen == [b"%PDF-1.4"] and list(tmp_path.iterdir()) == [] and len(queue) == 0


def test_task_cleans_up_when_ingest_raises(queue, free_slot, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("unexpected")
    _task_env(monkeypatch, boom)
    r, p = queue.reserve(), ingestion.PdfPayload.spool(b"%PDF-1.4")
    with pytest.raises(RuntimeError):
        ingestion.run_ingestion_task(uuid.uuid4(), uuid.uuid4(), p, r)
    assert list(tmp_path.iterdir()) == [] and len(queue) == 0


def test_task_cleans_up_when_document_left_processing_while_queued(queue, free_slot, tmp_path, monkeypatch):
    _task_env(monkeypatch, lambda *a, **k: pytest.fail("must not ingest"))
    monkeypatch.setattr(ingestion, "heartbeat", lambda d, doc, user: False)
    monkeypatch.setattr(ingestion, "QUEUE_HEARTBEAT_S", 0.01)
    r, p = queue.reserve(), ingestion.PdfPayload.spool(b"%PDF-1.4")
    free_slot.acquire()
    try:
        ingestion.run_ingestion_task(uuid.uuid4(), uuid.uuid4(), p, r)
    finally:
        free_slot.release()
    assert list(tmp_path.iterdir()) == [] and len(queue) == 0


def test_task_cleans_up_when_embedder_unavailable(queue, free_slot, tmp_path, monkeypatch):
    import app.database
    import app.knowledge.embeddings as embeddings

    def down():
        raise EmbeddingUnavailable("down")
    monkeypatch.setattr(app.database, "SessionLocal", FakeSession)
    monkeypatch.setattr(embeddings, "get_embedder", down)
    failed = []
    monkeypatch.setattr(ingestion, "_fail", lambda db, d, u, code: failed.append(code) or "failed")
    monkeypatch.setattr(ingestion, "heartbeat", lambda d, doc, user: True)
    r, p = queue.reserve(), ingestion.PdfPayload.spool(b"%PDF-1.4")
    ingestion.run_ingestion_task(uuid.uuid4(), uuid.uuid4(), p, r)
    assert failed == ["embedding_failed"] and list(tmp_path.iterdir()) == [] and len(queue) == 0


def test_spooled_upload_ingests_end_to_end(db, queue, tmp_path):
    user = uuid.uuid4()
    data = pdf()
    doc_id = accepted(db, user, data)
    payload = ingestion.PdfPayload.spool(data)
    assert ingestion.ingest_document(db, document_id=doc_id, user_id=user, data=payload, embedder=EMB) == "ready"
    assert n_chunks(db, doc_id) > 0 and list(tmp_path.iterdir()) == []
