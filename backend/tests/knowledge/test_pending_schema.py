# Owner: B
"""B-011: pending migration 0004 applies and reverses on a real Postgres (needs TEST_DATABASE_URL)."""
import uuid

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.models_knowledge import Course, Document, DocumentChunk


@pytest.fixture
def db(db_session, b_pending_schema):
    db_session.add(Course(id="tpend", title="t"))
    db_session.flush()
    return db_session


def test_tables_vector_column_and_rls(db):
    insp = inspect(db.connection())
    assert {"documents", "document_chunks"} <= set(insp.get_table_names())
    coltype = db.execute(text("select format_type(atttypid, atttypmod) from pg_attribute "
                              "where attrelid = 'document_chunks'::regclass and attname = 'embedding'")).scalar()
    assert coltype == "vector(384)"
    rls = dict(db.execute(text("select relname, relrowsecurity from pg_class "
                               "where relname in ('documents','document_chunks')")).all())
    assert rls == {"documents": True, "document_chunks": True}


def test_constraints_dedupe_cascade_and_cosine(db):
    user = uuid.uuid4()
    doc = Document(user_id=user, course_id="tpend", filename="a.pdf", sha256="a" * 64, byte_size=10, status="processing")
    db.add(doc)
    db.flush()
    with pytest.raises(IntegrityError):  # UNIQUE (user_id, sha256)
        with db.begin_nested():
            db.add(Document(user_id=user, course_id="tpend", filename="b.pdf", sha256="a" * 64, byte_size=1,
                            status="ready"))
            db.flush()
    with pytest.raises(IntegrityError):  # status check
        with db.begin_nested():
            db.add(Document(user_id=user, course_id="tpend", filename="c.pdf", sha256="c" * 64, byte_size=1,
                            status="weird"))
            db.flush()
    v1 = [1.0] + [0.0] * 383
    v2 = [0.0, 1.0] + [0.0] * 382
    for i, v in enumerate([v1, v2]):
        db.add(DocumentChunk(document_id=doc.id, user_id=user, course_id="tpend", chunk_index=i, page_start=1,
                             page_end=1, content=f"c{i}", embedding=v, embedding_model="m", embedding_dim=384))
    db.flush()
    sims = db.execute(text("select chunk_index, 1 - (embedding <=> CAST(:q AS vector)) from document_chunks "
                           "where document_id = :d order by embedding <=> CAST(:q AS vector)"),
                      {"q": str(v1), "d": doc.id}).all()
    assert [r[0] for r in sims] == [0, 1] and sims[0][1] == pytest.approx(1.0)
    db.delete(doc)
    db.flush()
    assert db.execute(text("select count(*) from document_chunks where document_id = :d"), {"d": doc.id}).scalar() == 0
