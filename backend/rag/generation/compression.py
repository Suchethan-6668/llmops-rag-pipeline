"""Step 8: Context compression — dedupe and extract relevant content."""

from __future__ import annotations

import logging
import re
from typing import Any

from backend.config import settings

logger = logging.getLogger("llmops.rag.generation.compression")

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _split_sentences(text: str) -> list[str]:
    parts = _SENTENCE_RE.split(text.strip())
    return [p.strip() for p in parts if p.strip()]


def _score_sentence(sentence: str, query_tokens: set[str]) -> float:
    sent_tokens = _tokenize(sentence)
    if not sent_tokens or not query_tokens:
        return 0.0
    return len(sent_tokens & query_tokens) / len(query_tokens)


def _compress_chunk_text(text: str, query: str, *, max_chars: int) -> str:
    """Extractive sentence filtering within a single chunk."""
    query_tokens = _tokenize(query)
    sentences = _split_sentences(text)
    if len(sentences) <= 1:
        return text[:max_chars]

    scored = sorted(
        ((s, _score_sentence(s, query_tokens)) for s in sentences),
        key=lambda item: item[1],
        reverse=True,
    )

    selected: list[str] = []
    total = 0
    for sentence, score in scored:
        if score <= 0 and selected:
            continue
        if total + len(sentence) + 1 > max_chars:
            break
        selected.append(sentence)
        total += len(sentence) + 1

    if not selected:
        return text[:max_chars]

    ordered = [s for s in sentences if s in set(selected)]
    return " ".join(ordered)[:max_chars]


def _dedupe_nodes(nodes: list[Any], threshold: float) -> list[Any]:
    """Remove near-duplicate chunks by Jaccard word overlap."""
    kept: list[Any] = []
    kept_tokens: list[set[str]] = []

    for node_with_score in nodes:
        try:
            text = node_with_score.node.get_content()
        except Exception:  # noqa: BLE001
            text = ""

        tokens = _tokenize(text)
        if not tokens:
            continue

        is_dup = False
        for existing_tokens in kept_tokens:
            if _jaccard(tokens, existing_tokens) >= threshold:
                is_dup = True
                break

        if is_dup:
            continue

        kept.append(node_with_score)
        kept_tokens.append(tokens)

    if len(kept) < len(nodes):
        logger.debug("Compression deduped %d → %d chunks.", len(nodes), len(kept))

    return kept


def compress_nodes(
    nodes: list[Any],
    query: str,
) -> tuple[list[Any], dict[str, Any]]:
    """Compress retrieved nodes to fit the context budget."""
    from llama_index.core.schema import NodeWithScore, TextNode

    trace: dict[str, Any] = {
        "enabled": settings.context_compression_enabled,
        "input_count": len(nodes),
        "input_chars": 0,
        "output_count": 0,
        "output_chars": 0,
        "method": "none",
    }

    if not nodes:
        return [], trace

    input_chars = sum(
        len(n.node.get_content()) for n in nodes  # type: ignore[union-attr]
    )
    trace["input_chars"] = input_chars

    if not settings.context_compression_enabled:
        trace["method"] = "disabled"
        trace["output_count"] = len(nodes)
        trace["output_chars"] = input_chars
        return nodes, trace

    working = _dedupe_nodes(nodes, settings.context_dedupe_threshold)

    max_total = settings.context_max_chars
    per_chunk_budget = max(200, max_total // max(len(working), 1))

    compressed: list[Any] = []
    total_chars = 0

    for node_with_score in working:
        try:
            original = node_with_score.node.get_content()
            metadata = dict(getattr(node_with_score.node, "metadata", {}) or {})
            node_id = node_with_score.node.node_id
            score = node_with_score.score
        except Exception:  # noqa: BLE001
            continue

        remaining = max_total - total_chars
        if remaining <= 0:
            break

        chunk_limit = min(per_chunk_budget, remaining)
        compressed_text = _compress_chunk_text(
            original, query, max_chars=chunk_limit
        )

        if not compressed_text.strip():
            continue

        new_node = TextNode(
            text=compressed_text,
            metadata=metadata,
            id_=node_id,
        )
        compressed.append(NodeWithScore(node=new_node, score=score))
        total_chars += len(compressed_text)

    trace["method"] = "dedupe+extractive"
    trace["output_count"] = len(compressed)
    trace["output_chars"] = total_chars
    trace["chars_saved"] = input_chars - total_chars

    logger.debug(
        "Context compression: %d chunks (%d chars) → %d chunks (%d chars)",
        len(nodes),
        input_chars,
        len(compressed),
        total_chars,
    )

    return compressed, trace
