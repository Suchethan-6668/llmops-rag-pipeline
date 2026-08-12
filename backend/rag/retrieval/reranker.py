"""Step 7: Reranking with FlashRank cross-encoder."""

from __future__ import annotations

import logging
from typing import Any

from backend.config import settings

logger = logging.getLogger("llmops.rag.retrieval.reranker")

_ranker: Any | None = None
_ranker_model: str | None = None
_ranker_lock = __import__("threading").Lock()


def _get_ranker() -> Any | None:
    global _ranker, _ranker_model

    if not settings.rerank_enabled:
        return None

    with _ranker_lock:
        if _ranker is not None and _ranker_model == settings.rerank_model:
            return _ranker

        try:
            from flashrank import Ranker

            _ranker = Ranker(
                model_name=settings.rerank_model,
                max_length=settings.rerank_max_length,
            )
            _ranker_model = settings.rerank_model
            logger.info("FlashRank reranker loaded: %s", settings.rerank_model)
            return _ranker
        except ImportError:
            logger.warning(
                "flashrank is not installed; reranking disabled. "
                "Install with: pip install flashrank"
            )
            return None
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to load FlashRank reranker: %s", exc)
            return None


def rerank_nodes(
    query: str,
    nodes: list[Any],
    *,
    top_k: int,
) -> tuple[list[Any], dict[str, Any]]:
    """Rerank candidate nodes with FlashRank; fall back to score order."""
    from llama_index.core.schema import NodeWithScore

    trace: dict[str, Any] = {
        "rerank_enabled": settings.rerank_enabled,
        "rerank_model": settings.rerank_model,
        "input_count": len(nodes),
        "output_count": min(len(nodes), top_k),
        "method": "score_order",
    }

    if not nodes:
        return [], trace

    if not settings.rerank_enabled:
        trace["method"] = "skipped"
        trace["reason"] = "disabled"
        return nodes[:top_k], trace

    # Always cross-encode when enabled — even if candidates already fit top_k —
    # so small candidate sets still get relevance reordering.
    ranker = _get_ranker()
    if ranker is None:
        trace["reason"] = "ranker_unavailable"
        return nodes[:top_k], trace

    try:
        from flashrank import RerankRequest

        passages = [
            {
                "id": str(idx),
                "text": node.node.get_content(),
                "meta": node.node.metadata,
            }
            for idx, node in enumerate(nodes)
        ]
        request = RerankRequest(query=query, passages=passages)
        ranked = ranker.rerank(request)

        reranked_nodes: list[Any] = []
        for item in ranked[:top_k]:
            idx = int(item["id"])
            score = float(item.get("score", 0.0))
            reranked_nodes.append(
                NodeWithScore(node=nodes[idx].node, score=score)
            )

        trace["method"] = "flashrank"
        trace["output_count"] = len(reranked_nodes)
        return reranked_nodes, trace

    except Exception as exc:  # noqa: BLE001
        logger.warning("Reranking failed, using original order: %s", exc)
        trace["method"] = "score_order"
        trace["reason"] = f"rerank_error:{exc}"
        return nodes[:top_k], trace
