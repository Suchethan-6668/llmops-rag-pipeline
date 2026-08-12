"""Step 6: Hybrid retrieval — dense vector + BM25 sparse search."""

from __future__ import annotations

import logging
from typing import Any

from backend.config import settings
from backend.rag.retrieval.bm25 import BM25Cache, BM25Index
from backend.rag.retrieval.fusion import reciprocal_rank_fusion
from backend.rag.retrieval.nodes import parse_filter_targets

logger = logging.getLogger("llmops.rag.retrieval.hybrid")


def _vector_retrieve(
    index: Any,
    query: str,
    *,
    top_k: int,
    filters: Any | None,
) -> list[Any]:
    retriever = index.as_retriever(similarity_top_k=top_k, filters=filters)
    return retriever.retrieve(query)


def hybrid_retrieve(
    index: Any,
    bm25_index: BM25Index,
    query: str,
    *,
    top_k: int,
    filters: Any | None,
) -> tuple[list[Any], dict[str, Any]]:
    """Retrieve using vector search, BM25, or RRF-hybrid fusion."""
    filenames, sections, tenant_user_id = parse_filter_targets(filters)
    trace: dict[str, Any] = {
        "method": "vector_only",
        "vector_count": 0,
        "bm25_count": 0,
    }

    vector_results = _vector_retrieve(index, query, top_k=top_k, filters=filters)
    trace["vector_count"] = len(vector_results)

    if not settings.hybrid_retrieval_enabled:
        return vector_results, trace

    bm25_results = bm25_index.retrieve(
        query,
        top_k=top_k,
        filenames=filenames,
        sections=sections,
        user_id=tenant_user_id,
    )
    trace["bm25_count"] = len(bm25_results)

    if not bm25_results:
        trace["method"] = "vector_only"
        return vector_results, trace

    fused = reciprocal_rank_fusion([vector_results, bm25_results])
    trace["method"] = "hybrid_rrf"
    trace["fused_count"] = len(fused)
    return fused[:top_k], trace


class HybridRetriever:
    """Hybrid retriever with per-user BM25 cache."""

    def __init__(self) -> None:
        self._bm25_cache = BM25Cache()

    def invalidate_user(self, user_id: str) -> None:
        self._bm25_cache.invalidate(user_id)

    def retrieve_multi_query(
        self,
        index: Any,
        chroma_collection: Any | None,
        user_id: str,
        queries: list[str],
        *,
        top_k: int,
        filters: Any | None,
    ) -> tuple[list[Any], dict[str, Any]]:
        """Run hybrid retrieval across multiple queries, fuse, return top candidates."""
        candidate_k = max(
            top_k,
            top_k * settings.hybrid_candidate_multiplier,
            top_k * max(1, len(queries)),
        )

        bm25_index = self._bm25_cache.get_or_build(user_id, chroma_collection)

        per_query_results: list[list[Any]] = []
        hybrid_traces: list[dict[str, Any]] = []

        for query_text in queries:
            if not query_text or not query_text.strip():
                continue
            results, trace = hybrid_retrieve(
                index,
                bm25_index,
                query_text,
                top_k=candidate_k,
                filters=filters,
            )
            per_query_traces = trace
            hybrid_traces.append(per_query_traces)
            per_query_results.append(results)

        from backend.rag.retrieval.fusion import merge_query_results

        merged = merge_query_results(per_query_results, top_k=candidate_k)

        aggregate_trace: dict[str, Any] = {
            "hybrid_enabled": settings.hybrid_retrieval_enabled,
            "candidate_k": candidate_k,
            "query_count": len(per_query_results),
            "pre_fusion_count": sum(len(r) for r in per_query_results),
            "post_fusion_count": len(merged),
            "per_query": hybrid_traces,
        }
        if hybrid_traces:
            aggregate_trace["method"] = hybrid_traces[-1].get("method", "vector_only")

        return merged, aggregate_trace
