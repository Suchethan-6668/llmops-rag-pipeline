"""Phase 2 query pipeline: understand → transform → route."""

from __future__ import annotations

import logging
from typing import Any

from backend.config import settings
from backend.rag.query.catalog import build_catalog_from_chroma
from backend.rag.query.routing import route_query
from backend.rag.query.transformation import transform_query
from backend.rag.query.understanding import understand_query
from backend.rag.types import QueryIntent, QueryPipelineResult, QueryTransformation, QueryUnderstanding, RouteDecision

logger = logging.getLogger("llmops.rag.query.pipeline")


class QueryPipeline:
    """Steps 3–5: query understanding, transformation, and routing."""

    def run(
        self,
        question: str,
        *,
        chroma_collection: Any | None = None,
        user_selected_filenames: list[str] | None = None,
    ) -> QueryPipelineResult:
        if not settings.query_pipeline_enabled:
            understanding = QueryUnderstanding(
                original_query=question.strip(),
                intent=QueryIntent.GENERAL,
            )
            transformation = QueryTransformation(retrieval_queries=[question.strip()])
            routing = RouteDecision(
                target_filenames=list(user_selected_filenames or []),
                search_all=not user_selected_filenames,
                reason="pipeline_disabled",
            )
            return QueryPipelineResult(
                understanding=understanding,
                transformation=transformation,
                routing=routing,
            )

        understanding = understand_query(question)
        transformation = transform_query(understanding)
        catalog = build_catalog_from_chroma(chroma_collection)
        routing = route_query(
            understanding,
            catalog,
            user_selected_filenames=user_selected_filenames,
        )

        logger.info(
            "Query pipeline: intent=%s queries=%d routed=%s",
            understanding.intent.value,
            len(transformation.retrieval_queries),
            routing.target_filenames or "all",
        )

        return QueryPipelineResult(
            understanding=understanding,
            transformation=transformation,
            routing=routing,
        )
