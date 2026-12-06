# Owner: B
"""
Build-time download of the configured embedding model into EMBEDDING_CACHE_DIR (D-033, D-049), so the
runtime never downloads. Use it in the deployment build step:

    EMBEDDING_CACHE_DIR=/opt/models python -m app.knowledge.fetch_model

Embeds one warm-up string through the app's own embedder (custom models such as the int8 export are
registered the same way as at runtime). Exit code 1 if the model cannot be loaded.
"""
from __future__ import annotations

import sys


def main() -> int:
    from app.config import get_settings
    from app.knowledge.embeddings import EmbeddingUnavailable, get_embedder

    s = get_settings()
    try:
        emb = get_embedder()
        vec = emb.embed_documents(["warm up"])[0]
    except EmbeddingUnavailable as e:
        print(f"embedding model unavailable: {e}", file=sys.stderr)
        return 1
    print(f"{emb.model_id}: dim {len(vec)}, cache {s.embedding_cache_dir or '(fastembed default)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
