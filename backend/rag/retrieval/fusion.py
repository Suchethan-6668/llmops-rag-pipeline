"""Reciprocal Rank Fusion for hybrid retrieval."""

from __future__ import annotations

from typing import Any

from backend.config import settings


def reciprocal_rank_fusion(
    result_lists: list[list[Any]],
    *,
    rrf_k: int | None = None,
) -> list[Any]:
    """Merge multiple ranked lists using Reciprocal Rank Fusion (RRF)."""
    from llama_index.core.schema import NodeWithScore

    k = rrf_k if rrf_k is not None else settings.hybrid_rrf_k
    fused_scores: dict[str, float] = {}
    nodes_by_id: dict[str, Any] = {}

    for results in result_lists:
        for rank, node_with_score in enumerate(results):
            node = node_with_score.node
            node_id = node.node_id
            nodes_by_id[node_id] = node
            fused_scores[node_id] = fused_scores.get(node_id, 0.0) + 1.0 / (
                k + rank + 1
            )

    ranked_ids = sorted(fused_scores.keys(), key=lambda nid: fused_scores[nid], reverse=True)
    return [
        NodeWithScore(node=nodes_by_id[nid], score=fused_scores[nid])
        for nid in ranked_ids
    ]


def merge_query_results(
    per_query_results: list[list[Any]],
    *,
    top_k: int,
    rrf_k: int | None = None,
) -> list[Any]:
    """Fuse results from multiple transformed queries, return top_k."""
    if not per_query_results:
        return []
    if len(per_query_results) == 1:
        return per_query_results[0][:top_k]

    fused = reciprocal_rank_fusion(per_query_results, rrf_k=rrf_k)
    return fused[:top_k]
