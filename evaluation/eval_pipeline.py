"""Offline RAG evaluation harness powered by Ragas.

Flow
----
1. Load the seed dataset (``test_dataset.json``).
2. Call the *running* FastAPI ``/query`` endpoint for every question, collecting
   the generated answer and the retrieved contexts.
3. Score the collected samples with Ragas **Faithfulness** and **Answer
   Relevance** metrics, using Gemini (via the LangChain bridge) as both the
   judge LLM and the embedding model.
4. Write a timestamped Markdown report next to this script.

Usage
-----
    # 1. Backend must already be running (see project README launch script).
    # 2. Upload a relevant document via the Streamlit UI or the /upload endpoint.
    python -m evaluation.eval_pipeline
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import requests

# Reuse the backend's settings so the API URL / model names stay in sync.
try:
    from backend.config import settings

    BACKEND_URL: str = settings.backend_url
    JUDGE_LLM_MODEL: str = settings.llm_model
    JUDGE_EMBED_MODEL: str = settings.embedding_model
    GOOGLE_API_KEY: str = settings.google_api_key
except Exception:  # noqa: BLE001 - allow standalone execution
    import os

    BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
    JUDGE_LLM_MODEL = os.getenv("LLM_MODEL", "models/gemini-2.5-flash")
    JUDGE_EMBED_MODEL = os.getenv("EMBEDDING_MODEL", "models/gemini-embedding-001")
    GOOGLE_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", "")

logger = logging.getLogger("llmops.eval")
logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

HERE: Path = Path(__file__).resolve().parent
DATASET_PATH: Path = HERE / "test_dataset.json"
REPORT_DIR: Path = HERE / "results"


# ---------------------------------------------------------------------------
# Step 1 + 2: load dataset and collect live answers from the backend
# ---------------------------------------------------------------------------
def load_dataset(path: Path = DATASET_PATH) -> List[Dict[str, Any]]:
    """Load the seed evaluation samples from JSON."""
    if not path.exists():
        raise FileNotFoundError(f"Evaluation dataset not found: {path}")
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    samples = data.get("samples", [])
    if not samples:
        raise ValueError("Dataset contains no samples.")
    return samples


def query_backend(question: str, timeout: float = 120.0) -> Dict[str, Any]:
    """POST a single question to the FastAPI /query endpoint."""
    url = f"{BACKEND_URL.rstrip('/')}/query"
    resp = requests.post(url, json={"question": question}, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def collect_samples(samples: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run every question through the backend, returning enriched records."""
    collected: List[Dict[str, Any]] = []
    for sample in samples:
        question = sample["question"]
        ground_truth = sample.get("ground_truth", "")
        try:
            result = query_backend(question)
            answer = result.get("answer", "")
            contexts = result.get("contexts", []) or []
        except Exception as exc:  # noqa: BLE001
            logger.error("Query failed for '%s': %s", question, exc)
            answer, contexts = f"[ERROR] {exc}", []

        # Faithfulness cannot be computed without retrieved contexts; guard it.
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


# ---------------------------------------------------------------------------
# Step 3: score with Ragas (version-tolerant)
# ---------------------------------------------------------------------------
def _build_ragas_judges() -> Dict[str, Any]:
    """Wrap Gemini as the Ragas evaluator LLM + embeddings."""
    from langchain_google_genai import (
        ChatGoogleGenerativeAI,
        GoogleGenerativeAIEmbeddings,
    )
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper

    # LangChain expects bare model ids (no "models/" prefix for chat models).
    chat_model = JUDGE_LLM_MODEL.replace("models/", "")
    llm = ChatGoogleGenerativeAI(
        model=chat_model, google_api_key=GOOGLE_API_KEY, temperature=0.0
    )
    embeddings = GoogleGenerativeAIEmbeddings(
        model=JUDGE_EMBED_MODEL, google_api_key=GOOGLE_API_KEY
    )
    return {
        "llm": LangchainLLMWrapper(llm),
        "embeddings": LangchainEmbeddingsWrapper(embeddings),
    }


def run_ragas(collected: List[Dict[str, Any]]) -> Dict[str, float]:
    """Compute Faithfulness + Answer Relevance, returning a {metric: score} map."""
    judges = _build_ragas_judges()
    from ragas.metrics import answer_relevancy, faithfulness

    metrics = [faithfulness, answer_relevancy]

    # --- Preferred path: Ragas >= 0.2 EvaluationDataset API ---------------
    try:
        from ragas import EvaluationDataset, evaluate

        records = [
            {
                "user_input": item["question"],
                "response": item["answer"],
                "retrieved_contexts": item["contexts"],
                "reference": item["ground_truth"],
            }
            for item in collected
        ]
        dataset = EvaluationDataset.from_list(records)
        result = evaluate(
            dataset=dataset,
            metrics=metrics,
            llm=judges["llm"],
            embeddings=judges["embeddings"],
        )
        return _normalize_scores(result)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Ragas 0.2 API path failed (%s); trying legacy API.", exc)

    # --- Fallback: legacy Ragas 0.1 HuggingFace-Dataset API ---------------
    from datasets import Dataset
    from ragas import evaluate

    hf = Dataset.from_dict(
        {
            "question": [i["question"] for i in collected],
            "answer": [i["answer"] for i in collected],
            "contexts": [i["contexts"] for i in collected],
            "ground_truth": [i["ground_truth"] for i in collected],
        }
    )
    result = evaluate(
        hf,
        metrics=metrics,
        llm=judges["llm"],
        embeddings=judges["embeddings"],
    )
    return _normalize_scores(result)


def _normalize_scores(result: Any) -> Dict[str, float]:
    """Coerce a Ragas result object into a plain {metric_name: mean_score} dict."""
    scores: Dict[str, float] = {}

    # Newer Ragas exposes ``.to_pandas()``; mean over numeric columns is robust.
    try:
        df = result.to_pandas()
        for col in df.columns:
            series = df[col]
            if series.dtype.kind in {"f", "i"}:
                scores[col] = float(series.mean())
        if scores:
            return scores
    except Exception:  # noqa: BLE001
        pass

    # Otherwise treat it like a dict-ish mapping.
    try:
        for key, value in dict(result).items():
            try:
                scores[key] = float(value)
            except (TypeError, ValueError):
                continue
    except Exception:  # noqa: BLE001
        pass

    return scores


# ---------------------------------------------------------------------------
# Step 4: render a Markdown report
# ---------------------------------------------------------------------------
def write_report(
    collected: List[Dict[str, Any]], scores: Dict[str, float]
) -> Path:
    """Write a Markdown evaluation report and return its path."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
    report_path = REPORT_DIR / f"evaluation_report_{stamp}.md"

    def fmt(value: float) -> str:
        return f"{value:.4f}"

    lines: List[str] = []
    lines.append("# LLMOps RAG Pipeline - Evaluation Report")
    lines.append("")
    lines.append(f"- **Generated (UTC):** {stamp}")
    lines.append(f"- **Backend:** {BACKEND_URL}")
    lines.append(f"- **Judge LLM:** {JUDGE_LLM_MODEL}")
    lines.append(f"- **Judge Embeddings:** {JUDGE_EMBED_MODEL}")
    lines.append(f"- **Samples evaluated:** {len(collected)}")
    lines.append("")

    lines.append("## Aggregate Metrics")
    lines.append("")
    if scores:
        lines.append("| Metric | Score |")
        lines.append("| --- | --- |")
        for name, value in scores.items():
            lines.append(f"| {name} | {fmt(value)} |")
    else:
        lines.append("> No scores were produced (check backend + API key).")
    lines.append("")

    lines.append("## Per-Sample Detail")
    lines.append("")
    for idx, item in enumerate(collected, start=1):
        lines.append(f"### {idx}. {item['question']}")
        lines.append("")
        lines.append(f"**Ground truth:** {item['ground_truth']}")
        lines.append("")
        lines.append(f"**Model answer:** {item['answer']}")
        lines.append("")
        lines.append(f"**Retrieved contexts:** {len(item['contexts'])}")
        lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def main() -> int:
    """Run the full evaluation pipeline. Returns a process exit code."""
    logger.info("Loading evaluation dataset from %s", DATASET_PATH)
    try:
        samples = load_dataset()
    except Exception as exc:  # noqa: BLE001
        logger.error("Could not load dataset: %s", exc)
        return 1

    # Confirm the backend is reachable before doing expensive work.
    try:
        health = requests.get(f"{BACKEND_URL.rstrip('/')}/health", timeout=15)
        health.raise_for_status()
        indexed = health.json().get("index", {}).get("indexed_chunks", 0)
        if not indexed:
            logger.warning(
                "Backend reports 0 indexed chunks. Upload a document first or "
                "metrics will be meaningless."
            )
    except Exception as exc:  # noqa: BLE001
        logger.error(
            "Backend not reachable at %s (%s). Start it before evaluating.",
            BACKEND_URL,
            exc,
        )
        return 2

    logger.info("Collecting answers from the backend...")
    collected = collect_samples(samples)

    logger.info("Scoring with Ragas (Faithfulness + Answer Relevance)...")
    try:
        scores = run_ragas(collected)
    except Exception as exc:  # noqa: BLE001
        logger.error("Ragas scoring failed: %s", exc)
        scores = {}

    report_path = write_report(collected, scores)
    logger.info("Report written to %s", report_path)

    if scores:
        logger.info("Aggregate scores: %s", scores)
    return 0


if __name__ == "__main__":
    sys.exit(main())
