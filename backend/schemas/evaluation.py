from __future__ import annotations

from pydantic import BaseModel, Field

from backend.config import settings


class RagasSampleInput(BaseModel):
    question: str = Field(..., min_length=1)
    ground_truth: str = ""


class RagasRunRequest(BaseModel):
    """Run Ragas on the seed dataset or custom samples via the live RAG pipeline."""

    samples: list[RagasSampleInput] | None = Field(
        default=None,
        description="Custom samples; omit to use evaluation/test_dataset.json.",
    )
    top_k: int = Field(default=settings.top_k_retrieval, ge=1, le=50)
    write_report: bool = True


class RagasScoreRequest(BaseModel):
    """Score one Q/A pair with Ragas, optionally by running the RAG pipeline first."""

    question: str = Field(..., min_length=1)
    answer: str | None = Field(
        default=None,
        description="Answer to score. Omit when run_rag=true to generate via RAG.",
    )
    contexts: list[str] | None = Field(
        default=None,
        description="Retrieved contexts for faithfulness. Required unless run_rag=true.",
    )
    ground_truth: str = ""
    run_rag: bool = Field(
        default=False,
        description="When true, run the RAG pipeline for question and score the result.",
    )
    top_k: int = Field(default=settings.top_k_retrieval, ge=1, le=50)


class RagasCollectedSample(BaseModel):
    question: str
    answer: str
    contexts: list[str]
    ground_truth: str = ""


class HallucinationSummary(BaseModel):
    faithfulness: float | None
    hallucination_risk: str
    interpretation: str
    thresholds: dict[str, float]


class RagasRunResponse(BaseModel):
    scores: dict[str, float]
    samples: list[RagasCollectedSample]
    sample_count: int
    report_path: str | None = None
    hallucination: HallucinationSummary


class RagasScoreResponse(BaseModel):
    scores: dict[str, float]
    sample: RagasCollectedSample
    hallucination: HallucinationSummary
