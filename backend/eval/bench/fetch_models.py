# Owner: B
"""Build-time download of every variant's model into EMBEDDING_CACHE_DIR (runtime is offline)."""
from __future__ import annotations

import os

from eval.bench.variants import VARIANTS, register_custom_models


def main() -> None:
    from fastembed import TextEmbedding

    register_custom_models()
    cache = os.environ.get("EMBEDDING_CACHE_DIR") or None
    for model in sorted({v["model"] for v in VARIANTS.values()}):
        vec = next(iter(TextEmbedding(model_name=model, cache_dir=cache, threads=1).embed(["warm up"])))
        assert len(vec) == 384, (model, len(vec))
        print(f"cached {model} (dim {len(vec)})")


if __name__ == "__main__":
    main()
