"""Chunking strategies for the ingestion pipeline."""

from __future__ import annotations

from typing import Any

from backend.config import settings
from backend.rag.types import LoadedDocument


def build_node_parser() -> Any:
    """Return a LlamaIndex node parser based on configuration.

    Strategies:
    - ``sentence`` (default): SentenceSplitter with character chunk budgets.
    - ``recursive``: hierarchical separators approximating RecursiveCharacterTextSplitter.
    - ``token``: TokenTextSplitter when available (falls back to sentence).
    """
    strategy = (settings.chunking_strategy or "sentence").strip().lower()

    if strategy == "recursive":
        from llama_index.core.node_parser import SentenceSplitter

        # SentenceSplitter with smaller effective windows + overlap approximates
        # recursive character splitting for RAG without an extra dependency.
        # Prefer HierarchicalNodeParser when the installed LlamaIndex exposes it.
        try:
            from llama_index.core.node_parser import HierarchicalNodeParser

            return HierarchicalNodeParser.from_defaults(
                chunk_sizes=[
                    max(settings.chunk_size * 2, settings.chunk_size + 128),
                    settings.chunk_size,
                    max(128, settings.chunk_size // 2),
                ]
            )
        except Exception:  # noqa: BLE001
            return SentenceSplitter(
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
                paragraph_separator="\n\n",
                secondary_chunking_regex="[^,.;。？！]+[,.;。？！]?",
            )

    if strategy == "token":
        try:
            from llama_index.core.node_parser import TokenTextSplitter

            return TokenTextSplitter(
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )
        except Exception:  # noqa: BLE001
            pass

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

    if hasattr(parser, "get_nodes_from_documents"):
        nodes = parser.get_nodes_from_documents(documents)
    else:
        nodes = []
        for doc in documents:
            nodes.extend(parser.get_nodes_from_documents([doc]))

    # Hierarchical parsers may return parent+child nodes; keep leaf-sized chunks.
    if (settings.chunking_strategy or "").strip().lower() == "recursive":
        leaf_nodes = [
            n
            for n in nodes
            if not getattr(n, "child_nodes", None)
            and getattr(n, "parent_node", None) is not None
        ]
        if leaf_nodes:
            nodes = leaf_nodes

    for node in nodes:
        try:
            node.metadata.setdefault("file_name", loaded.file_name)
            node.metadata.setdefault("file_type", loaded.file_type)
            node.metadata.setdefault("content_hash", loaded.content_hash)
            node.metadata.setdefault(
                "chunking_strategy",
                (settings.chunking_strategy or "sentence").strip().lower(),
            )
        except Exception:  # noqa: BLE001
            pass

    return nodes
