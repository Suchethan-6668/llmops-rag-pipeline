"""BM25 sparse retrieval backed by rank-bm25."""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

logger = logging.getLogger("llmops.rag.retrieval.bm25")

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


class BM25Index:
    """In-memory BM25 index over indexed document chunks."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._nodes: list[Any] = []
        self._bm25: Any | None = None
        self._corpus_tokens: list[list[str]] = []

    @property
    def size(self) -> int:
        return len(self._nodes)

    def rebuild(self, chroma_collection: Any | None) -> None:
        from backend.rag.retrieval.nodes import load_nodes_from_chroma

        with self._lock:
            self._nodes = load_nodes_from_chroma(chroma_collection)
            self._corpus_tokens = [_tokenize(node.get_content()) for node in self._nodes]
            self._bm25 = None

            if not self._nodes:
                return

            try:
                from rank_bm25 import BM25Okapi

                self._bm25 = BM25Okapi(self._corpus_tokens)
                logger.debug("BM25 index rebuilt with %d chunks.", len(self._nodes))
            except ImportError:
                logger.warning(
                    "rank-bm25 is not installed; BM25 retrieval disabled. "
                    "Install with: pip install rank-bm25"
                )

    def retrieve(
        self,
        query: str,
        *,
        top_k: int,
        filenames: list[str] | None = None,
        sections: list[str] | None = None,
        user_id: str | None = None,
    ) -> list[Any]:
        from llama_index.core.schema import NodeWithScore

        from backend.rag.retrieval.nodes import _matches_metadata_filter

        with self._lock:
            if not self._bm25 or not self._nodes:
                return []

            query_tokens = _tokenize(query)
            if not query_tokens:
                return []

            raw_scores = self._bm25.get_scores(query_tokens)
            filename_set = {n.strip() for n in (filenames or []) if n and n.strip()} or None
            section_set = {s.strip() for s in (sections or []) if s and s.strip()} or None
            user_set = {user_id.strip()} if user_id and user_id.strip() else None

            scored: list[tuple[float, Any]] = []
            for score, node in zip(raw_scores, self._nodes, strict=False):
                if score <= 0:
                    continue
                metadata = getattr(node, "metadata", {}) or {}
                if not _matches_metadata_filter(
                    metadata,
                    filenames=filename_set,
                    sections=section_set,
                    user_ids=user_set,
                ):
                    continue
                scored.append((float(score), node))

            scored.sort(key=lambda item: item[0], reverse=True)
            return [
                NodeWithScore(node=node, score=score)
                for score, node in scored[:top_k]
            ]


class BM25Cache:
    """Per-user BM25 index cache with invalidation on ingest/delete."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._indexes: dict[str, BM25Index] = {}

    def get_or_build(self, user_id: str, chroma_collection: Any | None) -> BM25Index:
        with self._lock:
            index = self._indexes.get(user_id)
            if index is None or index.size == 0:
                index = BM25Index()
                index.rebuild(chroma_collection)
                self._indexes[user_id] = index
            return index

    def invalidate(self, user_id: str) -> None:
        with self._lock:
            self._indexes.pop(user_id, None)

    def rebuild(self, user_id: str, chroma_collection: Any | None) -> BM25Index:
        with self._lock:
            index = BM25Index()
            index.rebuild(chroma_collection)
            self._indexes[user_id] = index
            return index
