"""Step 4: Query transformation — multi-query expansion and optional HyDE."""

from __future__ import annotations

import logging

from backend.config import settings
from backend.rag.types import QueryIntent, QueryTransformation, QueryUnderstanding

logger = logging.getLogger("llmops.rag.query.transformation")


def _keyword_query(understanding: QueryUnderstanding) -> str:
    parts = understanding.keywords[:6]
    if understanding.entities:
        parts = list(understanding.entities[:3]) + parts
    return " ".join(parts) if parts else understanding.original_query


def _intent_rephrase(understanding: QueryUnderstanding) -> str | None:
    query = understanding.original_query
    intent = understanding.intent

    if intent == QueryIntent.SUMMARIZATION:
        topic = " ".join(understanding.keywords[:4]) or query
        return f"main points and overview of {topic}"

    if intent == QueryIntent.DEFINITION:
        topic = understanding.entities[0] if understanding.entities else (
            " ".join(understanding.keywords[:3]) or query
        )
        return f"definition and explanation of {topic}"

    if intent == QueryIntent.LIST:
        topic = " ".join(understanding.keywords[:4]) or query
        return f"list of items related to {topic}"

    if intent == QueryIntent.COMPARISON:
        return f"differences and similarities: {query}"

    return None


def _generate_hyde_passage(understanding: QueryUnderstanding) -> str | None:
    """HyDE: generate a hypothetical document passage for embedding-based retrieval."""
    try:
        from backend.rag_engine import _build_llm

        llm = _build_llm()
        prompt = (
            "Write a short factual paragraph (3-5 sentences) that would appear in a "
            "document and directly answer the following question. "
            "Do not say 'I don't know' — write as if the answer exists in a real document.\n\n"
            f"Question: {understanding.original_query}"
        )
        response = llm.complete(prompt)
        passage = str(getattr(response, "text", response)).strip()
        return passage if len(passage) > 40 else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("HyDE generation failed: %s", exc)
        return None


def transform_query(understanding: QueryUnderstanding) -> QueryTransformation:
    """Produce multiple retrieval queries from the understood user question."""
    if understanding.skips_retrieval:
        return QueryTransformation(
            retrieval_queries=[],
            hyde_passage=None,
            method="skipped_non_rag",
        )

    queries: list[str] = [understanding.original_query]

    keyword_variant = _keyword_query(understanding)
    if keyword_variant.lower() != understanding.original_query.lower():
        queries.append(keyword_variant)

    rephrase = _intent_rephrase(understanding)
    if rephrase and rephrase.lower() not in {q.lower() for q in queries}:
        queries.append(rephrase)

    max_queries = max(1, settings.query_multi_query_count)
    queries = queries[:max_queries]

    hyde_passage: str | None = None
    method = "multi_query"

    if settings.query_use_hyde:
        hyde_passage = _generate_hyde_passage(understanding)
        if hyde_passage:
            queries.append(hyde_passage)
            method = "multi_query+hyde"

    logger.debug(
        "Query transformation: %d retrieval queries (method=%s)",
        len(queries),
        method,
    )

    return QueryTransformation(
        retrieval_queries=queries,
        hyde_passage=hyde_passage,
        method=method,
    )
