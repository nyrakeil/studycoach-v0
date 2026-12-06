# Owner: B. B-003 embedding benchmark image (D-007).
# Mirrors the Render runtime: Python 3.12.8 (backend/runtime.txt), model downloaded at BUILD time
# into a cache directory so the runtime never touches the network (run with --network=none).
#
#   docker build -f backend/eval/bench/Dockerfile -t studycoach-bench-emb backend/eval
#   docker run --rm --memory=512m --memory-swap=512m --cpus=0.1 --network=none studycoach-bench-emb
FROM python:3.12.8-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    FASTEMBED_CACHE_PATH=/opt/models

RUN pip install fastembed==0.9.1 pypdf==7.2.0

# Build-time model download (the equivalent of a Render build-command step).
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/models')" \
 && du -sh /opt/models

# Runtime is offline: the HF hub must not be contacted.
ENV HF_HUB_OFFLINE=1

COPY synthetic_pdf.py /bench/synthetic_pdf.py
COPY bench/bench_embeddings.py /bench/bench/bench_embeddings.py
WORKDIR /bench
ENTRYPOINT ["python", "/bench/bench/bench_embeddings.py"]
