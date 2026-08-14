"""Shared Ragas scoring helpers for CLI and FastAPI evaluation endpoints."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import settings

logger = logging.getLogger("llmops.eval.ragas")

HERE: Path = Path(__file__).resolve().parent
DEFAULT_DATASET_PATH: Path = HERE / "test_dataset.json"
DEFAULT_REPORT_DIR: Path = HERE / "results"

# Faithfulness below these thresholds indicates increasing hallucination risk.
HALLUCINATION_HIGH_THRESHOLD = 0.40
HALLUCINATION_MEDIUM_THRESHOLD = 0.65


def load_dataset(path: Path = DEFAULT_DATASET_PATH) -> list[dict[str, Any]]:
    """Load evaluation samples from JSON."""
    if not path.exists():
        raise FileNotFoundError(f"Evaluation dataset not found: {path}")
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    samples = data.get("samples", [])
    if not samples:
        raise ValueError("Dataset contains no samples.")
    return samples


def build_ragas_judges() -> dict[str, Any]:
    """Wrap Gemini as the Ragas evaluator LLM + embeddings."""
    from langchain_google_genai import (
        ChatGoogleGenerativeAI,
        GoogleGenerativeAIEmbeddings,
    )
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper

    chat_model = settings.llm_model.replace("models/", "")
    llm = ChatGoogleGenerativeAI(
        model=chat_model,
        google_api_key=settings.google_api_key,
        temperature=0.0,
    )
    embeddings = GoogleGenerativeAIEmbeddings(
        model=settings.embedding_model,
        google_api_key=settings.google_api_key,
    )
    return {
        "llm": LangchainLLMWrapper(llm),
        "embeddings": LangchainEmbeddingsWrapper(embeddings),
    }


def normalize_scores(result: Any) -> dict[str, float]:
    """Coerce a Ragas result object into a plain {metric_name: mean_score} dict."""
    scores: dict[str, float] = {}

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

    try:
        for key, value in dict(result).items():
            try:
                scores[key] = float(value)
            except (TypeError, ValueError):
                continue
    except Exception:  # noqa: BLE001
        pass

    return scores


def run_ragas(collected: list[dict[str, Any]]) -> dict[str, float]:
    """Compute Faithfulness + Answer Relevance, returning a {metric: score} map."""
    judges = build_ragas_judges()
    from ragas import EvaluationDataset, evaluate
    from ragas.metrics import answer_relevancy, faithfulness

    metrics = [faithfulness, answer_relevancy]
    records = [
        {
            "user_input": item["question"],
            "response": item["answer"],
            "retrieved_contexts": item["contexts"],
            "reference": item.get("ground_truth", ""),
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
    return normalize_scores(result)


def faithfulness_score(scores: dict[str, float]) -> float | None:
    """Return the aggregate faithfulness score from a Ragas result map."""
    for key in ("faithfulness", "Faithfulness"):
        if key in scores:
            return scores[key]
    return None


def classify_hallucination_risk(faithfulness: float | None) -> str:
    """Map faithfulness to a coarse hallucination risk label."""
    if faithfulness is None:
        return "unknown"
    if faithfulness < HALLUCINATION_HIGH_THRESHOLD:
        return "high"
    if faithfulness < HALLUCINATION_MEDIUM_THRESHOLD:
        return "medium"
    return "low"


def hallucination_summary(scores: dict[str, float]) -> dict[str, Any]:
    """Explain how Ragas faithfulness relates to hallucination risk."""
    faith = faithfulness_score(scores)
    risk = classify_hallucination_risk(faith)
    return {
        "faithfulness": faith,
        "hallucination_risk": risk,
        "interpretation": (
            "Faithfulness measures whether the answer is supported by retrieved "
            "contexts. Low faithfulness often indicates hallucinated or "
            "unsupported claims."
        ),
        "thresholds": {
            "high_risk_below": HALLUCINATION_HIGH_THRESHOLD,
            "medium_risk_below": HALLUCINATION_MEDIUM_THRESHOLD,
        },
    }


def write_report(
    collected: list[dict[str, Any]],
    scores: dict[str, float],
    *,
    report_dir: Path = DEFAULT_REPORT_DIR,
    backend_label: str | None = None,
) -> Path:
    """Write a Markdown evaluation report and return its path."""
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
    report_path = report_dir / f"evaluation_report_{stamp}.md"

    def fmt(value: float) -> str:
        return f"{value:.4f}"

    lines: list[str] = []
    lines.append("# LLMOps RAG Pipeline - Evaluation Report")
    lines.append("")
    lines.append(f"- **Generated (UTC):** {stamp}")
    lines.append(f"- **Backend:** {backend_label or settings.backend_url}")
    lines.append(f"- **Judge LLM:** {settings.llm_model}")
    lines.append(f"- **Judge Embeddings:** {settings.embedding_model}")
    lines.append(f"- **Samples evaluated:** {len(collected)}")
    lines.append("")

    summary = hallucination_summary(scores)
    lines.append("## Hallucination Risk (from Faithfulness)")
    lines.append("")
    lines.append(f"- **Aggregate faithfulness:** {summary['faithfulness']}")
    lines.append(f"- **Hallucination risk:** {summary['hallucination_risk']}")
    lines.append(f"- {summary['interpretation']}")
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
        lines.append(f"**Ground truth:** {item.get('ground_truth', '')}")
        lines.append("")
        lines.append(f"**Model answer:** {item['answer']}")
        lines.append("")
        lines.append(f"**Retrieved contexts:** {len(item['contexts'])}")
        lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def collect_from_rag_engine(
    samples: list[dict[str, Any]],
    *,
    user_id: str,
    top_k: int | None = None,
    query_fn: Any | None = None,
) -> list[dict[str, Any]]:
    """Run each sample through the RAG engine and return enriched records."""
    if query_fn is None:
        from backend.rag_engine import get_rag_engine

        engine = get_rag_engine()
        query_fn = engine.query

    collected: list[dict[str, Any]] = []
    for sample in samples:
        question = sample["question"]
        ground_truth = sample.get("ground_truth", "")
        try:
            result = query_fn(
                question,
                top_k=top_k,
                user_id=user_id,
            )
            answer = str(result.get("answer", ""))
            contexts = result.get("contexts", []) or []
        except Exception as exc:  # noqa: BLE001
            logger.error("RAG query failed for '%s': %s", question, exc)
            answer, contexts = f"[ERROR] {exc}", []

        if not contexts:
            contexts = ["(no context retrieved)"]

        collected.append(
            {
                "question": question,
                "answer": answer,
                "contexts": contexts,
                "ground_truth": ground_truth,
            }
        )
    return collected
