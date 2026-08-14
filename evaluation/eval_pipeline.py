"""Ragas eval: test_dataset.json → /threads/{id}/messages OR in-process RAG → results/*.md"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import requests

from evaluation.ragas_core import (
    DEFAULT_DATASET_PATH,
    collect_from_rag_engine,
    load_dataset,
    run_ragas,
    write_report,
)

# Reuse the backend's settings so the API URL / model names stay in sync.
try:
    from backend.config import settings

    BACKEND_URL: str = settings.backend_url
except Exception:  # noqa: BLE001 - allow standalone execution
    BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

logger = logging.getLogger("llmops.eval")
logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

HERE: Path = Path(__file__).resolve().parent
DATASET_PATH: Path = DEFAULT_DATASET_PATH


# ---------------------------------------------------------------------------
# HTTP collection (legacy CLI path — hits live API)
# ---------------------------------------------------------------------------
def _eval_thread_id(timeout: float = 30.0) -> str:
    """Return an eval thread id, creating one if needed (no auth)."""
    base = BACKEND_URL.rstrip("/")
    resp = requests.get(f"{base}/threads", timeout=timeout)
    resp.raise_for_status()
    threads = resp.json() or []
    if threads:
        return threads[0]["id"]
    resp = requests.post(
        f"{base}/threads",
        json={"title": "Ragas eval"},
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()["id"]


def query_backend_thread(
    question: str,
    thread_id: str,
    timeout: float = 120.0,
) -> Dict[str, Any]:
    """POST a question via /threads/{id}/messages (no auth)."""
    url = f"{BACKEND_URL.rstrip('/')}/threads/{thread_id}/messages"
    resp = requests.post(
        url,
        json={"content": question, "use_history": False},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    return {
        "answer": data.get("answer", ""),
        "contexts": data.get("contexts", []) or [],
    }


def collect_samples_http(samples: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run every question through the backend HTTP API."""
    thread_id = _eval_thread_id()
    collected: List[Dict[str, Any]] = []
    for sample in samples:
        question = sample["question"]
        ground_truth = sample.get("ground_truth", "")
        try:
            result = query_backend_thread(question, thread_id)
            answer = result.get("answer", "")
            contexts = result.get("contexts", []) or []
        except Exception as exc:  # noqa: BLE001
            logger.error("Query failed for '%s': %s", question, exc)
            answer, contexts = f"[ERROR] {exc}", []

        if not contexts:
            contexts = ["(no context retrieved)"]

        logger.info("Collected answer for: %s", question[:60])
        collected.append(
            {
                "question": question,
                "answer": answer,
                "contexts": contexts,
                "ground_truth": ground_truth,
            }
        )
    return collected


def _default_user_id() -> str:
    """Resolve the local default user id for in-process CLI evaluation."""
    import asyncio

    from backend.db.session import get_session_factory
    from backend.users import _get_or_create_default_user

    async def _resolve() -> str:
        factory = get_session_factory()
        async with factory() as session:
            user = await _get_or_create_default_user(session)
            await session.commit()
            return str(user.id)

    return asyncio.run(_resolve())


def collect_samples_inprocess(
    samples: List[Dict[str, Any]],
    *,
    user_id: str,
) -> List[Dict[str, Any]]:
    """Run every question through the RAG engine in-process (no HTTP)."""
    collected = collect_from_rag_engine(samples, user_id=user_id)
    for item in collected:
        logger.info("Collected answer for: %s", item["question"][:60])
    return collected


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def main() -> int:
    """Run the full evaluation pipeline. Returns a process exit code."""
    use_api = os.getenv("EVAL_USE_HTTP", "").lower() in {"1", "true", "yes"}

    logger.info("Loading evaluation dataset from %s", DATASET_PATH)
    try:
        samples = load_dataset(DATASET_PATH)
    except Exception as exc:  # noqa: BLE001
        logger.error("Could not load dataset: %s", exc)
        return 1

    if use_api:
        try:
            health = requests.get(f"{BACKEND_URL.rstrip('/')}/health", timeout=15)
            health.raise_for_status()
            index = health.json().get("index", {})
            if not index.get("globals_configured") and not index.get("active_user_indexes"):
                logger.warning(
                    "Backend reports no active indexes. Upload a document first or "
                    "metrics will be meaningless."
                )
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "Backend not reachable at %s (%s). Start it before evaluating.",
                BACKEND_URL,
                exc,
            )
            return 2

        logger.info("Collecting answers via HTTP (%s)...", BACKEND_URL)
        collected = collect_samples_http(samples)
        backend_label = BACKEND_URL
    else:
        logger.info("Collecting answers in-process via RAG engine...")
        user_id = _default_user_id()
        collected = collect_samples_inprocess(samples, user_id=user_id)
        backend_label = "in-process RAG engine"

    logger.info("Scoring with Ragas (Faithfulness + Answer Relevance)...")
    try:
        scores = run_ragas(collected)
    except Exception as exc:  # noqa: BLE001
        logger.error("Ragas scoring failed: %s", exc)
        scores = {}

    report_path = write_report(collected, scores, backend_label=backend_label)
    logger.info("Report written to %s", report_path)

    if scores:
        logger.info("Aggregate scores: %s", scores)
    return 0


if __name__ == "__main__":
    sys.exit(main())
