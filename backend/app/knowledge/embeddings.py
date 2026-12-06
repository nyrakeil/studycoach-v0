# Owner: B
"""
Embedding module (B-013; D-007). The ONLY module that imports the embedding library
(ARCHITECTURE §2 dependency rules).

Providers (setting EMBEDDING_PROVIDER):
  fastembed  default `Xenova/bge-small-en-v1.5-int8` (D-049): bge-small-en-v1.5 as a dynamic-int8
             ONNX export (Xenova/bge-small-en-v1.5, onnx/model_quantized.onnx, CLS pooling), 384
             dims, registered with fastembed as a custom model on first load. Integrated benchmark
             (local Docker, 512 MB / 0.1 CPU, n=1): peak RSS 278 MB vs 369 MB for the fp model.
             Download it at BUILD time into EMBEDDING_CACHE_DIR (`python -m app.knowledge.fetch_model`).
             Loaded lazily on first use. Any fastembed model name also works (e.g. BAAI/bge-small-en-v1.5).
  hash       deterministic bag-of-words hashing, 384 dims, no download. For tests and local
             dev only; refused when ENVIRONMENT=production. Its vectors are NOT comparable
             with fastembed vectors: every chunk records embedding_model and retrieval
             filters on it, so the two never mix.

Queries get the BGE v1.5 retrieval instruction prefix; passages are embedded as-is.
Every vector is L2-normalised, so cosine similarity = dot product.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
from functools import lru_cache
from typing import Protocol, Sequence

from app.config import get_settings

logger = logging.getLogger(__name__)

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
HASH_MODEL_ID = "hash-bow-v1"
DIM = 384

# Models fastembed does not ship, registered on first load. The ID is what chunks record in
# embedding_model, so it names the exact weights (int8), not just the repository (D-049).
BGE_INT8_MODEL_ID = "Xenova/bge-small-en-v1.5-int8"
CUSTOM_MODELS: dict[str, dict] = {
    BGE_INT8_MODEL_ID: {"hf": "Xenova/bge-small-en-v1.5", "model_file": "onnx/model_quantized.onnx",
                        "pooling": "CLS", "normalization": True,
                        "description": "bge-small-en-v1.5, dynamic int8 ONNX export (Xenova)"},
}
_register_lock = threading.Lock()


def register_custom_model(model_id: str) -> bool:
    """Register model_id with fastembed if it is one of CUSTOM_MODELS (idempotent). Returns True
    for a custom model. Imports fastembed, so call it only where the model is about to load."""
    spec = CUSTOM_MODELS.get(model_id)
    if spec is None:
        return False
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    with _register_lock:
        if not any(m["model"].lower() == model_id.lower() for m in TextEmbedding.list_supported_models()):
            TextEmbedding.add_custom_model(model=model_id, pooling=PoolingType[spec["pooling"]],
                                           normalization=spec["normalization"], sources=ModelSource(hf=spec["hf"]),
                                           dim=DIM, model_file=spec["model_file"], description=spec["description"])
    return True


class EmbeddingUnavailable(RuntimeError):
    """The embedding model could not be loaded or run (maps to 503 dependency_unavailable)."""


class Embedder(Protocol):
    model_id: str
    dim: int

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def _normalise(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n > 0 else v


class HashEmbedder:
    """Signed feature hashing of lower-cased word unigrams and bigrams. Similar wording gives
    similar vectors, which is enough to test retrieval plumbing deterministically."""

    model_id = HASH_MODEL_ID
    dim = DIM
    _TOKEN = re.compile(r"[a-z0-9]+")

    def _vec(self, text: str) -> list[float]:
        toks = self._TOKEN.findall((text or "").lower())
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
        v = [0.0] * self.dim
        for f in feats:
            h = hashlib.blake2b(f.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            v[idx] += 1.0 if h[4] & 1 else -1.0
        return _normalise(v)

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class FastEmbedEmbedder:
    dim = DIM

    def __init__(self, model_id: str, *, cache_dir: str | None, batch_size: int, threads: int):
        self.model_id = model_id
        self._cache_dir = cache_dir or None  # empty setting = fastembed default
        self._batch_size = max(1, batch_size)
        self._threads = max(1, threads)
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    try:
                        from fastembed import TextEmbedding  # heavy import (~1 s per CPU-second)

                        register_custom_model(self.model_id)
                        self._model = TextEmbedding(model_name=self.model_id, cache_dir=self._cache_dir,
                                                    threads=self._threads)
                    except Exception as e:  # missing model files, ONNX errors, out of memory
                        logger.error("embedding model load failed: %s", type(e).__name__)
                        raise EmbeddingUnavailable("embedding model unavailable") from e
        return self._model

    def _run(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        try:
            vecs = [[float(x) for x in v] for v in model.embed(texts, batch_size=self._batch_size)]
        except Exception as e:
            logger.error("embedding failed: %s", type(e).__name__)
            raise EmbeddingUnavailable("embedding failed") from e
        if any(len(v) != self.dim for v in vecs):
            raise EmbeddingUnavailable(f"unexpected embedding dimension (expected {self.dim})")
        return [_normalise(v) for v in vecs]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._run(list(texts)) if texts else []

    def embed_query(self, text: str) -> list[float]:
        return self._run([BGE_QUERY_PREFIX + text])[0]


@lru_cache
def get_embedder() -> Embedder:
    """Process-wide embedder from settings (the model is loaded lazily on first use)."""
    s = get_settings()
    provider = s.embedding_provider.strip().lower()
    if provider == "hash":
        if s.environment.lower() == "production":
            raise EmbeddingUnavailable("EMBEDDING_PROVIDER=hash is for tests/dev only")
        return HashEmbedder()
    if provider == "fastembed":
        return FastEmbedEmbedder(s.embedding_model, cache_dir=s.embedding_cache_dir,
                                 batch_size=s.embedding_batch_size, threads=s.embedding_threads)
    raise EmbeddingUnavailable(f"unknown EMBEDDING_PROVIDER {provider!r}")
