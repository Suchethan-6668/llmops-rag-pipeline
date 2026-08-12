"""Step 10: Response validation — faithfulness and relevance gates."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from backend.config import settings

logger = logging.getLogger("llmops.rag.generation.validation")

_WORD_RE = re.compile(r"[a-z0-9]+")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass(slots=True)
class ValidationResult:
    """Output of the validation step."""

    passed: bool
    faithfulness_score: float
    relevance_score: float
    method: str = "heuristic"
    warnings: list[str] = field(default_factory=list)
    action_taken: str = "none"

    def to_trace_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "faithfulness_score": round(self.faithfulness_score, 4),
            "relevance_score": round(self.relevance_score, 4),
            "method": self.method,
            "warnings": self.warnings,
            "action_taken": self.action_taken,
            "min_faithfulness": settings.validation_min_faithfulness,
            "min_relevance": settings.validation_min_relevance,
        }


def _tokenize(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.lower()))


def _split_sentences(text: str) -> list[str]:
    parts = _SENTENCE_RE.split(text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 10]


def _faithfulness_heuristic(answer: str, contexts: list[str]) -> float:
    """Fraction of answer content tokens found in the retrieved contexts."""
    answer_tokens = _tokenize(answer)
    if not answer_tokens:
        return 0.0

    context_tokens: set[str] = set()
    for ctx in contexts:
        context_tokens |= _tokenize(ctx)

    if not context_tokens:
        return 0.0

    overlap = len(answer_tokens & context_tokens)
    return overlap / len(answer_tokens)


def _relevance_heuristic(question: str, answer: str) -> float:
    """Fraction of question keywords addressed in the answer."""
    # Drop ultra-common function words so relevance isn't inflated.
    stop = {
        "a",
        "an",
        "the",
        "and",
        "or",
        "to",
        "of",
        "in",
        "on",
        "for",
        "is",
        "are",
        "was",
        "were",
        "what",
        "which",
        "who",
        "how",
        "why",
        "when",
        "where",
        "do",
        "does",
        "did",
        "can",
        "could",
        "please",
        "tell",
        "me",
        "about",
    }
    question_tokens = {t for t in _tokenize(question) if t not in stop and len(t) > 2}
    if not question_tokens:
        return 1.0

    answer_tokens = _tokenize(answer)
    if not answer_tokens:
        return 0.0

    overlap = len(question_tokens & answer_tokens)
    return min(1.0, overlap / max(len(question_tokens), 1))


def _sentence_grounding_check(answer: str, contexts: list[str]) -> list[str]:
    """Flag answer sentences with low context overlap."""
    warnings: list[str] = []
    context_tokens: set[str] = set()
    for ctx in contexts:
        context_tokens |= _tokenize(ctx)

    min_grounding = settings.validation_min_sentence_grounding
    for sentence in _split_sentences(answer):
        sent_tokens = _tokenize(sentence)
        if not sent_tokens:
            continue
        overlap = len(sent_tokens & context_tokens) / len(sent_tokens)
        if overlap < min_grounding:
            warnings.append(f"Low grounding: '{sentence[:80]}…'")

    return warnings[:3]


def _empty_context_guard(answer: str, contexts: list[str]) -> ValidationResult | None:
    """Fail closed when the model answered without any retrieved context."""
    if contexts:
        return None
    stripped = (answer or "").strip()
    if not stripped:
        return ValidationResult(
            passed=False,
            faithfulness_score=0.0,
            relevance_score=0.0,
            method="empty_context_guard",
            warnings=["No retrieved context and empty answer."],
        )
    # Allow explicit "I don't know" style refusals without punishing them.
    lowered = stripped.lower()
    if any(
        phrase in lowered
        for phrase in (
            "could not find",
            "don't know",
            "do not know",
            "not enough information",
            "no documents",
            "indexed documents",
        )
    ):
        return ValidationResult(
            passed=True,
            faithfulness_score=1.0,
            relevance_score=1.0,
            method="empty_context_refusal",
            warnings=[],
            action_taken="none",
        )
    return ValidationResult(
        passed=False,
        faithfulness_score=0.0,
        relevance_score=0.0,
        method="empty_context_guard",
        warnings=["Answer produced without retrieved context."],
    )


def _llm_faithfulness_check(question: str, answer: str, contexts: list[str]) -> float | None:
    """Optional LLM judge for faithfulness (0.0–1.0)."""
    try:
        from backend.rag_engine import _build_llm

        context_preview = "\n---\n".join(contexts[:4])[:3000]
        prompt = (
            "Rate whether the ANSWER is fully supported by the CONTEXT (0.0 to 1.0). "
            "Reply with ONLY a decimal number.\n\n"
            f"QUESTION: {question}\n\n"
            f"CONTEXT:\n{context_preview}\n\n"
            f"ANSWER: {answer}\n\n"
            "Score:"
        )
        llm = _build_llm()
        response = llm.complete(prompt)
        raw = str(getattr(response, "text", response)).strip()
        score = float(raw.split()[0])
        return max(0.0, min(1.0, score))
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM faithfulness check failed: %s", exc)
        return None


def validate_response(
    question: str,
    answer: str,
    contexts: list[str],
) -> ValidationResult:
    """Validate answer faithfulness and relevance against retrieved contexts."""
    if not settings.validation_enabled:
        return ValidationResult(
            passed=True,
            faithfulness_score=1.0,
            relevance_score=1.0,
            method="disabled",
            action_taken="skipped",
        )

    empty_guard = _empty_context_guard(answer, contexts)
    if empty_guard is not None:
        return empty_guard

    faithfulness = _faithfulness_heuristic(answer, contexts)
    relevance = _relevance_heuristic(question, answer)
    method = "heuristic"
    warnings = _sentence_grounding_check(answer, contexts)

    if settings.validation_use_llm:
        llm_score = _llm_faithfulness_check(question, answer, contexts)
        if llm_score is not None:
            faithfulness = (faithfulness + llm_score) / 2.0
            method = "heuristic+llm"

    # Sentence-level grounding failures count against the pass gate when severe.
    severe_ungrounded = len(warnings) >= 2
    passed = (
        faithfulness >= settings.validation_min_faithfulness
        and relevance >= settings.validation_min_relevance
        and not severe_ungrounded
    )

    if not passed:
        if faithfulness < settings.validation_min_faithfulness:
            warnings.append(
                f"Faithfulness {faithfulness:.2f} below threshold "
                f"{settings.validation_min_faithfulness:.2f}"
            )
        if relevance < settings.validation_min_relevance:
            warnings.append(
                f"Relevance {relevance:.2f} below threshold "
                f"{settings.validation_min_relevance:.2f}"
            )
        if severe_ungrounded:
            warnings.append("Multiple sentences failed grounding checks.")

    return ValidationResult(
        passed=passed,
        faithfulness_score=faithfulness,
        relevance_score=relevance,
        method=method,
        warnings=warnings,
    )


def apply_validation_policy(answer: str, validation: ValidationResult) -> tuple[str, str]:
    """Apply configured action when validation fails."""
    if validation.passed or not settings.validation_enabled:
        return answer, "none"

    action = settings.validation_fail_action.lower().strip()

    if action == "disclaimer":
        disclaimer = (
            "\n\n*(Note: This answer may not be fully supported by the indexed "
            "documents. Please verify against the source material.)*"
        )
        return answer + disclaimer, "disclaimer_appended"

    if action == "reject":
        return (
            "I could not produce a sufficiently grounded answer from the indexed "
            "documents. Try rephrasing your question or uploading more relevant material.",
            "answer_rejected",
        )

    return answer, "warn_only"


def record_validation_span(validation: ValidationResult) -> None:
    """Attach validation scores to the active OpenTelemetry span (Phoenix)."""
    try:
        from opentelemetry import trace

        span = trace.get_current_span()
        if not span.is_recording():
            return
        span.set_attribute("rag.validation.passed", validation.passed)
        span.set_attribute("rag.validation.faithfulness", validation.faithfulness_score)
        span.set_attribute("rag.validation.relevance", validation.relevance_score)
        span.set_attribute("rag.validation.method", validation.method)
    except Exception:  # noqa: BLE001
        pass
