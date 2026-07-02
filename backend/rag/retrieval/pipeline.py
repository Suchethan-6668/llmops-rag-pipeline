"""Phase 3 retrieval pipeline: hybrid search + reranking."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from backend.config import settings
from backend.rag.retrieval.hybrid import HybridRetriever
from backend.rag.retrieval.reranker import rerank_nodes

logger = logging.getLogger("llmops.rag.retrieval.pipeline")


@dataclass(slots=True)
class RetrievalResult:
    """Output of Steps 6–7: hybrid retrieval + reranking."""

    nodes: list[Any] = field(default_factory=list)
    hybrid_trace: dict[str, Any] = field(default_factory=dict)
    rerank_trace: dict[str, Any] = field(default_factory=dict)

    def to_trace_dict(self) -> dict[str, Any]:
        return {
            "hybrid": self.hybrid_trace,
            "rerank": self.rerank_trace,
            "final_count": len(self.nodes),
        }


class RetrievalPipeline:
    """Steps 6–7: hybrid BM25+vector retrieval with FlashRank reranking."""

    def __init__(self) -> None:
        self._hybrid = HybridRetriever()

    def invalidate_user(self, user_id: str) -> None:
        self._hybrid.invalidate_user(user_id)

    def retrieve(
        self,
        index: Any,
        chroma_collection: Any | None,
        user_id: str,
        queries: list[str],
        original_query: str,
        *,
        top_k: int,
        filters: Any | None,
    ) -> RetrievalResult:
        if not queries:
            queries = [original_query]

        candidates, hybrid_trace = self._hybrid.retrieve_multi_query(
            index,
            chroma_collection,
            user_id,
            queries,
            top_k=top_k,
            filters=filters,
        )

        rerank_input_k = min(
            len(candidates),
            max(top_k, top_k * settings.hybrid_candidate_multiplier),
        )
        rerank_candidates = candidates[:rerank_input_k]

        final_nodes, rerank_trace = rerank_nodes(
            original_query,
            rerank_candidates,
            top_k=top_k,
        )

        logger.info(
            "Retrieval pipeline: hybrid=%s → %d candidates → rerank=%s → %d final",
            hybrid_trace.get("method", "vector_only"),
            len(candidates),
            rerank_trace.get("method", "skipped"),
            len(final_nodes),
        )

        return RetrievalResult(
            nodes=final_nodes,
            hybrid_trace=hybrid_trace,
            rerank_trace=rerank_trace,
        )
