"""Phase 4 generation pipeline: compress → prompt → validate."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from backend.config import settings
from backend.rag.generation.compression import compress_nodes
from backend.rag.generation.prompts import build_prompt_metadata, build_prompt_template
from backend.rag.generation.validation import (
    ValidationResult,
    apply_validation_policy,
    record_validation_span,
    validate_response,
)
from backend.rag.types import QueryIntent

logger = logging.getLogger("llmops.rag.generation.pipeline")


@dataclass(slots=True)
class GenerationPrepareResult:
    """Prepared inputs for LLM synthesis (Steps 8–9)."""

    compressed_nodes: list[Any] = field(default_factory=list)
    prompt_template: Any = None
    prompt_metadata: dict[str, str] = field(default_factory=dict)
    compression_trace: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class GenerationResult:
    """Full output of the Phase 4 generation pipeline."""

    prepare: GenerationPrepareResult
    answer: str
    validation: ValidationResult
    contexts: list[str] = field(default_factory=list)

    def to_trace_dict(self) -> dict[str, Any]:
        return {
            "compression": self.prepare.compression_trace,
            "prompt": self.prepare.prompt_metadata,
            "validation": self.validation.to_trace_dict(),
        }


class GenerationPipeline:
    """Steps 8–10: context compression, prompt construction, validation."""

    def prepare(
        self,
        question: str,
        source_nodes: list[Any],
        intent: QueryIntent,
    ) -> GenerationPrepareResult:
        if not settings.generation_pipeline_enabled:
            return GenerationPrepareResult(
                compressed_nodes=source_nodes,
                prompt_template=None,
                prompt_metadata={"template": "default"},
                compression_trace={"enabled": False, "method": "pipeline_disabled"},
            )

        compressed, compression_trace = compress_nodes(source_nodes, question)
        template = build_prompt_template(intent)
        prompt_meta = build_prompt_metadata(intent)

        logger.info(
            "Generation prepare: intent=%s, chunks %d→%d, template=%s",
            intent.value,
            len(source_nodes),
            len(compressed),
            prompt_meta.get("template"),
        )

        return GenerationPrepareResult(
            compressed_nodes=compressed,
            prompt_template=template,
            prompt_metadata=prompt_meta,
            compression_trace=compression_trace,
        )

    def finalize(
        self,
        question: str,
        answer: str,
        contexts: list[str],
    ) -> tuple[str, ValidationResult]:
        """Run validation (Step 10) and apply policy."""
        validation = validate_response(question, answer, contexts)
        final_answer, action = apply_validation_policy(answer, validation)
        validation.action_taken = action
        record_validation_span(validation)

        logger.info(
            "Validation: passed=%s faithfulness=%.2f relevance=%.2f action=%s",
            validation.passed,
            validation.faithfulness_score,
            validation.relevance_score,
            action,
        )

        return final_answer, validation
