# Owner: B
"""
Embedding variants for the whole-app benchmark (B-003 rerun). All keep 384 dimensions, so none
needs a schema change. Applied by the bench wrapper only; production code is not modified.

baseline   fastembed BAAI/bge-small-en-v1.5 (= Qdrant/bge-small-en-v1.5-onnx-Q, already a
           quantized/optimized export), 1 thread, batch 1 (current production settings)
arena_off  same model, onnxruntime CPU memory arena disabled
bge_int8   Xenova/bge-small-en-v1.5 onnx/model_quantized.onnx (dynamic int8), CLS pooling
minilm     sentence-transformers/all-MiniLM-L6-v2 (max 256 tokens: truncates ~400-token chunks)
*_arena_off combinations of the above with the arena disabled.

Changing the model (bge_int8, minilm) changes the vectors: existing documents must be
re-embedded (embedding_model differs, retrieval filters on it), but the column stays vector(384).
"""
from __future__ import annotations

import os
from typing import Any

BGE = "BAAI/bge-small-en-v1.5"
BGE_INT8 = "Xenova/bge-small-en-v1.5"
MINILM = "sentence-transformers/all-MiniLM-L6-v2"

VARIANTS: dict[str, dict[str, Any]] = {
    "baseline": {"model": BGE, "session": {}},
    "arena_off": {"model": BGE, "session": {"enable_cpu_mem_arena": False}},
    "bge_int8": {"model": BGE_INT8, "session": {}},
    "bge_int8_arena_off": {"model": BGE_INT8, "session": {"enable_cpu_mem_arena": False}},
    "minilm": {"model": MINILM, "session": {}},
    "minilm_arena_off": {"model": MINILM, "session": {"enable_cpu_mem_arena": False}},
}


def register_custom_models() -> None:
    """Register the int8 BGE export with fastembed (idempotent). Imports fastembed (heavy)."""
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    if any(m["model"].lower() == BGE_INT8.lower() for m in TextEmbedding.list_supported_models()):
        return
    TextEmbedding.add_custom_model(model=BGE_INT8, pooling=PoolingType.CLS, normalization=True,
                                   sources=ModelSource(hf=BGE_INT8), dim=384,
                                   model_file="onnx/model_quantized.onnx",
                                   description="bge-small-en-v1.5 dynamic int8 (Xenova export)")


def configure(name: str) -> dict[str, Any]:
    """Set the env the app's settings read (before settings are first used). Returns the variant."""
    if name not in VARIANTS:
        raise SystemExit(f"unknown BENCH_VARIANT {name!r}; known: {list(VARIANTS)}")
    v = VARIANTS[name]
    os.environ["EMBEDDING_PROVIDER"] = "fastembed"
    os.environ["EMBEDDING_MODEL"] = v["model"]
    os.environ.setdefault("EMBEDDING_BATCH_SIZE", "1")
    os.environ.setdefault("EMBEDDING_THREADS", "1")
    return v


def patch_embedder(session_options: dict[str, Any]) -> None:
    """Lazily inject session options / custom models into the app's FastEmbedEmbedder.
    fastembed is imported only on the first embedding call, exactly as in production."""
    from app.knowledge import embeddings

    original = embeddings.FastEmbedEmbedder._load
    state = {"done": False}

    def _load(self):
        if not state["done"]:
            import fastembed

            register_custom_models()
            base = fastembed.TextEmbedding

            class PatchedTextEmbedding(base):  # type: ignore[misc, valid-type]
                def __init__(self, *a, **kw):
                    kw.update(session_options)
                    super().__init__(*a, **kw)

            fastembed.TextEmbedding = PatchedTextEmbedding
            state["done"] = True
        return original(self)

    embeddings.FastEmbedEmbedder._load = _load
