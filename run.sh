#!/usr/bin/env bash
# =============================================================================
# Launch the full LLMOps RAG stack: Phoenix (embedded via backend) + FastAPI +
# Streamlit. Each component runs as its own process. Ctrl+C tears them all down.
# =============================================================================
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_ROOT"

# Activate the virtual environment if present.
if [[ -d ".venv" ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

# Load env (so BACKEND_PORT / BACKEND_URL are available to this script).
BACKEND_HOST="${BACKEND_HOST:-0.0.0.0}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
BACKEND_URL="${BACKEND_URL:-http://localhost:${BACKEND_PORT}}"

PIDS=()
cleanup() {
  echo ""
  echo "Shutting down (pids: ${PIDS[*]:-none})..."
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

echo "==> Starting FastAPI backend (Uvicorn) on ${BACKEND_HOST}:${BACKEND_PORT}"
echo "    (the backend auto-launches an embedded Arize Phoenix UI at http://localhost:6006)"
# NOTE: --reload-dir backend ensures the auto-reloader only watches source code.
# Without this, ChromaDB writing to data/ during ingestion triggers constant
# reloads that interrupt long-running uploads.
uvicorn backend.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT" \
  --reload --reload-dir backend &
PIDS+=("$!")

# Give the backend a moment to bind the port + start Phoenix.
sleep 6

echo "==> Starting Streamlit frontend on http://localhost:8501"
BACKEND_URL="$BACKEND_URL" streamlit run frontend/app.py --server.port 8501 &
PIDS+=("$!")

echo ""
echo "All services launched:"
echo "  - FastAPI docs:      ${BACKEND_URL}/docs"
echo "  - Streamlit UI:      http://localhost:8501"
echo "  - Phoenix tracing:   http://localhost:6006"
echo ""
echo "Press Ctrl+C to stop everything."

# Wait on all background jobs.
wait
