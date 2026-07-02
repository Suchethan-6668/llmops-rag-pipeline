"""Chunking strategies for the ingestion pipeline."""

from __future__ import annotations

from typing import Any

from backend.config import settings
from backend.rag.types import LoadedDocument


def build_node_parser() -> Any:
    """Return a LlamaIndex node parser based on configuration."""
    from llama_index.core.node_parser import SentenceSplitter

    return SentenceSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )


def chunk_documents(
    documents: list[Any],
    loaded: LoadedDocument,
) -> list[Any]:
    """Split LlamaIndex documents into nodes with base metadata."""
    parser = build_node_parser()
    nodes = parser.get_nodes_from_documents(documents)

    for node in nodes:
        try:
            node.metadata.setdefault("file_name", loaded.file_name)
            node.metadata.setdefault("file_type", loaded.file_type)
            node.metadata.setdefault("content_hash", loaded.content_hash)
        except Exception:  # noqa: BLE001
            pass

    return nodes
