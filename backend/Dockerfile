# Exclusive FastAPI / RAG backend image (deploy independently of frontend).
#
# Build (from repository root):
#   docker build -f backend/Dockerfile -t llmops-backend:latest .
#
# Run (example):
#   docker run --rm -p 8000:8000 --env-file .env \
#     -e DATABASE_URL=postgresql+asyncpg://... \
#     -e AUTH_REQUIRED=false \
#     llmops-backend:latest
#
# Cloud: push this image alone; wire Postgres / secrets via platform env vars.
# Does not bundle or depend on the React frontend.

FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
      curl \
      build-essential \
      libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Build context = repository root (needs requirements.txt + alembic.ini + backend/)
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini .
COPY backend ./backend
COPY evaluation ./evaluation
COPY backend/docker-entrypoint.sh /docker-entrypoint.sh

RUN chmod +x /docker-entrypoint.sh \
    && mkdir -p /app/data/uploads /app/data/chroma /app/data/phoenix \
    && useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=45s --retries=8 \
  CMD curl -sf http://127.0.0.1:8000/health || exit 1

ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--loop", "asyncio", "--log-level", "info"]
