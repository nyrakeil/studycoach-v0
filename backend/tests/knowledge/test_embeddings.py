# Owner: B
"""B-013: embedding module. Offline: the real model is never loaded (fastembed is faked)."""
import math
import sys
import types

import pytest

from app.knowledge import embeddings as emb
from tests.conftest import set_env


@pytest.fixture(autouse=True)
def _clear():
    emb.get_embedder.cache_clear()
    yield
    set_env(EMBEDDING_PROVIDER=None, ENVIRONMENT=None)
    emb.get_embedder.cache_clear()


def cos(a, b):
    return sum(x * y for x, y in zip(a, b))


def test_hash_embedder_is_deterministic_normalised_and_similarity_aware():
    h = emb.HashEmbedder()
    a = h.embed_query("scaled dot product attention divides by sqrt d_k")
    assert len(a) == 384 and math.isclose(sum(x * x for x in a), 1.0, rel_tol=1e-9)
    assert a == h.embed_query("scaled dot product attention divides by sqrt d_k")
    close, far = h.embed_documents(["attention divides the dot product by sqrt d_k",
                                    "the cafeteria serves breakfast on weekdays"])
    assert cos(a, close) > cos(a, far)
    assert h.embed_documents([]) == []
    assert h.embed_query("") == [0.0] * 384  # no tokens -> zero vector (never NaN)


def test_provider_selection_and_production_guard():
    set_env(EMBEDDING_PROVIDER="hash")
    assert isinstance(emb.get_embedder(), emb.HashEmbedder)
    emb.get_embedder.cache_clear()
    set_env(EMBEDDING_PROVIDER="hash", ENVIRONMENT="production")
    with pytest.raises(emb.EmbeddingUnavailable):
        emb.get_embedder()
    emb.get_embedder.cache_clear()
    set_env(EMBEDDING_PROVIDER="nope", ENVIRONMENT="development")
    with pytest.raises(emb.EmbeddingUnavailable):
        emb.get_embedder()
    emb.get_embedder.cache_clear()
    set_env(EMBEDDING_PROVIDER="fastembed")
    e = emb.get_embedder()
    assert isinstance(e, emb.FastEmbedEmbedder) and e.model_id == "BAAI/bge-small-en-v1.5" and e._model is None


class _FakeModel:
    calls = []

    def __init__(self, model_name, cache_dir=None, threads=None):
        self.model_name = model_name

    def embed(self, texts, batch_size=1):
        _FakeModel.calls.append((list(texts), batch_size))
        for t in texts:
            yield [3.0, 4.0] + [0.0] * 382


def test_fastembed_wrapper_prefix_normalisation_and_batch(monkeypatch):
    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=_FakeModel))
    _FakeModel.calls.clear()
    e = emb.FastEmbedEmbedder("BAAI/bge-small-en-v1.5", cache_dir=None, batch_size=2, threads=1)
    q = e.embed_query("why scale?")
    assert _FakeModel.calls[-1] == ([emb.BGE_QUERY_PREFIX + "why scale?"], 2)
    assert q[:2] == pytest.approx([0.6, 0.8])
    assert len(e.embed_documents(["a", "b", "c"])) == 3 and _FakeModel.calls[-1][0] == ["a", "b", "c"]
    assert e.embed_documents([]) == []


def test_fastembed_failures_become_embedding_unavailable(monkeypatch):
    class Broken:
        def __init__(self, **kw):
            raise MemoryError("oom")

    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=Broken))
    with pytest.raises(emb.EmbeddingUnavailable):
        emb.FastEmbedEmbedder("m", cache_dir=None, batch_size=1, threads=1).embed_query("x")

    class WrongDim(_FakeModel):
        def embed(self, texts, batch_size=1):
            yield [1.0] * 10

    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=WrongDim))
    with pytest.raises(emb.EmbeddingUnavailable, match="dimension"):
        emb.FastEmbedEmbedder("m", cache_dir=None, batch_size=1, threads=1).embed_query("x")

    class RunFails(_FakeModel):
        def embed(self, texts, batch_size=1):
            raise RuntimeError("onnx")
            yield  # pragma: no cover

    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=RunFails))
    with pytest.raises(emb.EmbeddingUnavailable):
        emb.FastEmbedEmbedder("m", cache_dir=None, batch_size=1, threads=1).embed_documents(["x"])


def test_only_embeddings_module_imports_fastembed():
    import pathlib
    app = pathlib.Path(emb.__file__).resolve().parents[1]
    offenders = [str(p.relative_to(app)) for p in app.rglob("*.py")
                 if p.name != "embeddings.py" and "import fastembed" in p.read_text(encoding="utf-8")
                 or (p.name != "embeddings.py" and "from fastembed" in p.read_text(encoding="utf-8"))]
    assert offenders == []
