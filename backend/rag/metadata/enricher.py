"""Attach rich metadata to chunk nodes before vector indexing."""

from __future__ import annotations

from typing import Any

from backend.rag.types import ChunkMetadata, DocumentMetadata


def enrich_nodes(
    nodes: list[Any],
    *,
    doc_meta: DocumentMetadata,
    user_id: str,
) -> list[Any]:
    """Stamp every node with document- and chunk-level metadata."""
    total = len(nodes)

    for index, node in enumerate(nodes):
        text = ""
        try:
            text = node.get_content()
        except Exception:  # noqa: BLE001
            text = getattr(node, "text", "") or ""

        page_label = None
        section_title = None
        try:
            page_label = node.metadata.get("page_label")
            section_title = node.metadata.get("section_title")
        except Exception:  # noqa: BLE001
            pass

        chunk_meta = ChunkMetadata(
            file_name=doc_meta.file_name,
            file_type=doc_meta.file_type,
            content_hash=doc_meta.content_hash,
            user_id=user_id,
            chunk_index=index,
            total_chunks=total,
            page_label=str(page_label) if page_label else None,
            section_title=str(section_title) if section_title else None,
            document_title=doc_meta.document_title,
            keywords=doc_meta.keywords,
            char_count=len(text),
            word_count=len(text.split()),
            ingested_at=doc_meta.ingested_at,
        )

        try:
            node.metadata.update(chunk_meta.to_flat_dict())
        except Exception:  # noqa: BLE001
            pass

    return nodes
