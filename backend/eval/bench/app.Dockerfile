# Owner: B. Whole-app benchmark image (B-003 rerun). Build context: backend/
#   docker build -f eval/bench/app.Dockerfile -t studycoach-app-bench .
# Same Python as CI/Render target; models for every variant cached at build time, runtime offline.
# Bench-only entry point (eval/bench/app_bench.py): never use this image for production.
FROM python:3.12.8-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
ENV EMBEDDING_CACHE_DIR=/opt/models
RUN python -m eval.bench.fetch_models
ENV HF_HUB_OFFLINE=1

EXPOSE 8000
# PORT is set by Render; 8000 locally. One worker, like the free instance.
CMD ["sh", "-c", "exec uvicorn eval.bench.app_bench:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
