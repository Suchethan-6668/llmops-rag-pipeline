#!/usr/bin/env bash
# Stop LLMOps RAG stack processes bound to default ports (Mac-safe).
set -euo pipefail

PORTS=(8000 8501 6006)

for port in "${PORTS[@]}"; do
  pids=$(lsof -ti ":${port}" 2>/dev/null || true)
  if [[ -n "${pids}" ]]; then
    echo "Stopping process(es) on port ${port}: ${pids}"
    # shellcheck disable=SC2086
    kill -9 ${pids} 2>/dev/null || true
  else
    echo "No process on port ${port}"
  fi
done

echo "Done."
