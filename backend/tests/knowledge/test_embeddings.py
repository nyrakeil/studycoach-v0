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
    assert isinstance(e, emb.FastEmbedEmbedder) and e.model_id == emb.BGE_INT8_MODEL_ID and e._model is None
    assert emb.BGE_INT8_MODEL_ID == "Xenova/bge-small-en-v1.5-int8"  # D-049 default; chunks record it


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


# ---- int8 default (D-049) -------------------------------------------------------------------

def test_int8_custom_model_is_registered_once_with_its_weights():
    """Registry only: no download. Same export, file and pooling as the benchmarked bge_int8 variant."""
    from fastembed import TextEmbedding

    assert emb.register_custom_model("BAAI/bge-small-en-v1.5") is False  # shipped by fastembed
    assert emb.register_custom_model(emb.BGE_INT8_MODEL_ID) is True
    assert emb.register_custom_model(emb.BGE_INT8_MODEL_ID) is True  # idempotent: no "already registered"
    [m] = [m for m in TextEmbedding.list_supported_models() if m["model"] == emb.BGE_INT8_MODEL_ID]
    assert m["dim"] == 384 and m["model_file"] == "onnx/model_quantized.onnx"
    assert m["sources"]["hf"] == "Xenova/bge-small-en-v1.5"


def test_custom_model_is_registered_before_it_loads(monkeypatch):
    order = []
    monkeypatch.setattr(emb, "register_custom_model", lambda mid: order.append(("register", mid)))

    class Model(_FakeModel):
        def __init__(self, model_name, cache_dir=None, threads=None):
            order.append(("load", model_name))

    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=Model))
    e = emb.FastEmbedEmbedder(emb.BGE_INT8_MODEL_ID, cache_dir=None, batch_size=1, threads=1)
    assert len(e.embed_documents(["x"])[0]) == 384
    assert order == [("register", emb.BGE_INT8_MODEL_ID), ("load", emb.BGE_INT8_MODEL_ID)]


def test_registration_failure_is_embedding_unavailable(monkeypatch):
    def boom(mid):
        raise ValueError("bad registry")
    monkeypatch.setattr(emb, "register_custom_model", boom)
    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=_FakeModel))
    e = emb.FastEmbedEmbedder(emb.BGE_INT8_MODEL_ID, cache_dir=None, batch_size=1, threads=1)
    with pytest.raises(emb.EmbeddingUnavailable):
        e.embed_query("q")


def test_fetch_model_warms_the_configured_model(monkeypatch, capsys):
    from app.knowledge import fetch_model

    class E:
        model_id = emb.BGE_INT8_MODEL_ID

        def embed_documents(self, texts):
            return [[0.0] * 384]
    monkeypatch.setattr(emb, "get_embedder", lambda: E())
    assert fetch_model.main() == 0 and "Xenova/bge-small-en-v1.5-int8: dim 384" in capsys.readouterr().out

    def down():
        raise emb.EmbeddingUnavailable("no files")
    monkeypatch.setattr(emb, "get_embedder", down)
    assert fetch_model.main() == 1
