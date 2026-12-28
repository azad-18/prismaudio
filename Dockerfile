# Multi-stage production Dockerfile for PrismAudio (public-ready, CPU-fast out of the box)
FROM node:22-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PRISMAUDIO_ROOT=/app \
    PRISMAUDIO_DATA_DIR=/data \
    PRISMAUDIO_MAX_UPLOAD_MB=50 \
    PRISMAUDIO_MAX_DURATION_SEC=600

RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY backend/ ./backend/
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir .

COPY --from=frontend-build /app/frontend/dist ./frontend/dist

RUN useradd -m -u 1000 prismaudio \
    && mkdir -p /data \
    && chown -R prismaudio:prismaudio /app /data
USER prismaudio

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')" || exit 1

CMD ["sh", "-c", "uvicorn prismaudio.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
