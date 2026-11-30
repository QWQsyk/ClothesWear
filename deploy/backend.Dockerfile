# FastAPI backend. Build context: repository root.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# libgomp1: onnxruntime; fonts-noto-cjk: Chinese text on generated posters
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 fonts-noto-cjk curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend backend

# data/ (database, photos, models, secret.key) is a mounted volume, never baked into the image
RUN useradd --create-home --uid 1000 app && mkdir -p data && chown app:app data
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1
# one worker on purpose: try-on jobs and rate-limit counters live in process memory
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
