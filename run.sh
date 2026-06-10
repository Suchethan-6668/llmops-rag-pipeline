#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_ROOT"

if [[ -d ".venv" ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
elif [[ ! -f ".venv/bin/activate" ]]; then
  echo "WARNING: No .venv found. Run: python3 -m venv .venv && pip install -r requirements.txt"
fi

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

BACKEND_HOST="${BACKEND_HOST:-0.0.0.0}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
BACKEND_URL="${BACKEND_URL:-http://localhost:${BACKEND_PORT}}"
PHOENIX_UI_URL="${PHOENIX_UI_URL:-http://localhost:6006}"

PIDS=()
cleanup() {
  echo ""
  echo "Shutting down (pids: ${PIDS[*]:-none})..."
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

wait_for_backend() {
  local max_attempts=30
  local attempt=0
  echo "==> Waiting for backend health at ${BACKEND_URL}/health ..."
  while (( attempt < max_attempts )); do
    if curl -sf "${BACKEND_URL}/health" >/dev/null 2>&1; then
      return 0
    fi
    attempt=$((attempt + 1))
    sleep 1
  done
  echo "WARNING: Backend did not respond within ${max_attempts}s; starting frontend anyway."
  return 1
}

check_phoenix() {
  if curl -sf "${PHOENIX_UI_URL}" >/dev/null 2>&1; then
    echo "✓"
    return 0
  fi
  echo "○"
  return 1
}

echo "==> Applying database migrations (alembic upgrade head)"
alembic upgrade head

echo "==> Starting FastAPI backend (Uvicorn) on ${BACKEND_HOST}:${BACKEND_PORT}"
echo "    (the backend auto-launches an embedded Arize Phoenix UI at ${PHOENIX_UI_URL})"
uvicorn backend.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT" \
  --reload --reload-dir backend \
  --loop asyncio \
  --log-level warning --no-access-log &
PIDS+=("$!")

BACKEND_OK=false
if wait_for_backend; then
  BACKEND_OK=true
fi

FRONTEND_PORT="${FRONTEND_PORT:-8501}"

if [[ ! -d "frontend/node_modules" ]]; then
  echo "==> Installing frontend dependencies (first run)..."
  (cd frontend && npm install)
fi

echo "==> Starting frontend on http://localhost:${FRONTEND_PORT}"
(
  cd frontend
  BACKEND_URL="$BACKEND_URL" npm run dev -- --port "$FRONTEND_PORT" --strictPort
) &
PIDS+=("$!")

PHOENIX_MARK="○"
if check_phoenix >/dev/null; then
  PHOENIX_MARK="✓"
fi

echo ""
echo "Ready:"
if [[ "$BACKEND_OK" == true ]]; then
  echo "  ✓ API     ${BACKEND_URL}"
else
  echo "  ○ API     ${BACKEND_URL} (still starting — refresh the UI shortly)"
fi
echo "  ✓ UI      http://localhost:${FRONTEND_PORT}"
echo "  ${PHOENIX_MARK} Phoenix ${PHOENIX_UI_URL} (tracing optional)"
echo ""
echo "  FastAPI docs: ${BACKEND_URL}/docs"
echo "  Stop stack:   ./stop.sh  (or Ctrl+C here)"
echo ""

if [[ "$(uname -s)" == "Darwin" ]] && [[ "$BACKEND_OK" == true ]]; then
  open "http://localhost:8501" 2>/dev/null || true
fi

wait
