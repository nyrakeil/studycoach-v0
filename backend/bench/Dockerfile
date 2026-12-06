# backend/bench/Dockerfile (A-036, D-025). Benchmark image ONLY: never deployed.
# Emulates the Render free instance: run with --memory=512m --memory-swap=512m --cpus=0.1
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV DATABASE_URL=postgresql://bench:bench@127.0.0.1:1/bench \
    ANTHROPIC_API_KEY= \
    ENVIRONMENT=benchmark
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
