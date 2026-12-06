# Owner: B. Integrated benchmark image (INTEGRATION_PLAN §8.1). Benchmark ONLY: never deployed.
# Layer on top of A's backend/bench/Dockerfile (unchanged), built from the tracked files only:
#   git archive HEAD:backend | tar -x -C ctx && docker build -f ctx/bench/Dockerfile -t studycoach-bench ctx
#   docker build -f eval/bench/integrated.Dockerfile -t studycoach-integrated-bench eval/bench
# A's image already installs the merged requirements.txt (fastembed incl.); this adds the model
# cache at build time (runtime is offline) and the bench entry point (eval/bench/app_bench.py).
ARG BASE=studycoach-bench
FROM ${BASE}
ENV EMBEDDING_CACHE_DIR=/opt/models PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN python -m eval.bench.fetch_models
ENV HF_HUB_OFFLINE=1
# One worker, like the free instance (D-043).
CMD ["sh", "-c", "exec uvicorn eval.bench.app_bench:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
