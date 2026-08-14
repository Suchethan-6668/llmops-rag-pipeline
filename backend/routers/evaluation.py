"""Ragas evaluation endpoints (offline quality / hallucination benchmarking)."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.config import settings
from backend.db.models import User
from backend.instrumentation import attach_current_otel_context
from backend.rate_limit import limiter
from backend.rag_engine import get_rag_engine
from backend.schemas.evaluation import (
    HallucinationSummary,
    RagasCollectedSample,
    RagasRunRequest,
    RagasRunResponse,
    RagasScoreRequest,
    RagasScoreResponse,
)
from backend.users import get_current_user
from evaluation.ragas_core import (
    DEFAULT_DATASET_PATH,
    collect_from_rag_engine,
    hallucination_summary,
    load_dataset,
    run_ragas,
    write_report,
)

logger = logging.getLogger("llmops.evaluation")
router = APIRouter(prefix="/evaluation", tags=["evaluation"])


def _require_evaluation_enabled() -> None:
    if not settings.evaluation_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ragas evaluation endpoints are disabled (EVALUATION_ENABLED=false).",
        )


def _to_collected_sample(item: dict) -> RagasCollectedSample:
    return RagasCollectedSample(
        question=item["question"],
        answer=item["answer"],
        contexts=item["contexts"],
        ground_truth=item.get("ground_truth", ""),
    )


def _to_hallucination_summary(scores: dict[str, float]) -> HallucinationSummary:
    summary = hallucination_summary(scores)
    return HallucinationSummary(**summary)


@router.post("/ragas/run", response_model=RagasRunResponse)
@limiter.limit("3/hour")
async def run_ragas_dataset(
    request: Request,
    payload: RagasRunRequest,
    current_user: User = Depends(get_current_user),
) -> RagasRunResponse:
    """Run Ragas Faithfulness + Answer Relevance on a dataset through the RAG pipeline."""
    _require_evaluation_enabled()

    if payload.samples:
        samples = [s.model_dump() for s in payload.samples]
    else:
        try:
            samples = load_dataset(DEFAULT_DATASET_PATH)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc

    user_id = str(current_user.id)

    def _collect_and_score() -> tuple[list[dict], dict[str, float], Path | None]:
        engine = get_rag_engine()

        def _query(question: str, *, top_k: int | None, user_id: str):
            return attach_current_otel_context(
                lambda q=question, k=top_k, u=user_id: engine.query(q, k, u)
            )()

        collected = collect_from_rag_engine(
            samples,
            user_id=user_id,
            top_k=payload.top_k,
            query_fn=_query,
        )
        scores = run_ragas(collected)
        report_path: Path | None = None
        if payload.write_report:
            report_path = write_report(collected, scores)
        return collected, scores, report_path

    try:
        collected, scores, report_path = await asyncio.to_thread(_collect_and_score)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Ragas dataset evaluation failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Ragas evaluation failed: {exc}",
        ) from exc

    return RagasRunResponse(
        scores=scores,
        samples=[_to_collected_sample(item) for item in collected],
        sample_count=len(collected),
        report_path=str(report_path) if report_path else None,
        hallucination=_to_hallucination_summary(scores),
    )


@router.post("/ragas/score", response_model=RagasScoreResponse)
@limiter.limit("20/hour")
async def score_ragas_sample(
    request: Request,
    payload: RagasScoreRequest,
    current_user: User = Depends(get_current_user),
) -> RagasScoreResponse:
    """Score a single question/answer pair with Ragas (optionally run RAG first)."""
    _require_evaluation_enabled()

    user_id = str(current_user.id)

    if payload.run_rag:

        def _run_rag() -> dict:
            engine = get_rag_engine()
            return attach_current_otel_context(
                lambda: engine.query(
                    payload.question,
                    payload.top_k,
                    user_id,
                )
            )()

        try:
            result = await asyncio.to_thread(_run_rag)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"RAG query failed: {exc}",
            ) from exc

        answer = str(result.get("answer", ""))
        contexts = result.get("contexts", []) or ["(no context retrieved)"]
    else:
        if not payload.answer:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="answer is required when run_rag=false.",
            )
        answer = payload.answer
        contexts = payload.contexts or ["(no context retrieved)"]

    item = {
        "question": payload.question,
        "answer": answer,
        "contexts": contexts,
        "ground_truth": payload.ground_truth,
    }

    try:
        scores = await asyncio.to_thread(run_ragas, [item])
    except Exception as exc:  # noqa: BLE001
        logger.exception("Ragas scoring failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Ragas scoring failed: {exc}",
        ) from exc

    return RagasScoreResponse(
        scores=scores,
        sample=_to_collected_sample(item),
        hallucination=_to_hallucination_summary(scores),
    )
