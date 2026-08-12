"""Load LlamaIndex TextNodes from a Chroma collection."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("llmops.rag.retrieval.nodes")


def _matches_metadata_filter(
    metadata: dict[str, Any],
    *,
    filenames: set[str] | None,
    sections: set[str] | None,
    user_ids: set[str] | None = None,
) -> bool:
    if user_ids:
        uid = metadata.get("user_id")
        if not uid or str(uid) not in user_ids:
            return False
    if filenames:
        file_name = metadata.get("file_name")
        if not file_name or str(file_name) not in filenames:
            return False
    if sections:
        section = metadata.get("section_title")
        if not section or str(section) not in sections:
            return False
    return True


def load_nodes_from_chroma(
    chroma_collection: Any | None,
    *,
    filenames: list[str] | None = None,
    sections: list[str] | None = None,
    user_id: str | None = None,
) -> list[Any]:
    """Materialize TextNodes from Chroma for BM25 / reranking."""
    from llama_index.core.schema import TextNode

    if chroma_collection is None:
        return []

    try:
        records = chroma_collection.get(include=["documents", "metadatas"])
    except Exception:  # noqa: BLE001
        logger.exception("Failed to load nodes from Chroma.")
        return []

    ids = (records or {}).get("ids") or []
    documents = (records or {}).get("documents") or []
    metadatas = (records or {}).get("metadatas") or []

    filename_set = {n.strip() for n in (filenames or []) if n and n.strip()} or None
    section_set = {s.strip() for s in (sections or []) if s and s.strip()} or None
    user_set = {user_id.strip()} if user_id and user_id.strip() else None

    nodes: list[Any] = []
    for node_id, text, meta in zip(ids, documents, metadatas, strict=False):
        if not text or not str(text).strip():
            continue
        metadata = meta if isinstance(meta, dict) else {}
        if not _matches_metadata_filter(
            metadata,
            filenames=filename_set,
            sections=section_set,
            user_ids=user_set,
        ):
            continue
        nodes.append(
            TextNode(
                text=str(text),
                metadata=metadata,
                id_=str(node_id),
            )
        )
    return nodes


def parse_filter_targets(
    filters: Any | None,
) -> tuple[list[str] | None, list[str] | None, str | None]:
    """Extract filename, section, and user_id targets from MetadataFilters."""
    if filters is None:
        return None, None, None

    filenames: set[str] = set()
    sections: set[str] = set()
    user_ids: set[str] = set()

    def walk(node: Any) -> None:
        if node is None:
            return
        filters_list = getattr(node, "filters", None)
        if filters_list:
            for child in filters_list:
                walk(child)
            return
        key = getattr(node, "key", None)
        value = getattr(node, "value", None)
        if key == "file_name" and value:
            filenames.add(str(value))
        elif key == "section_title" and value:
            sections.add(str(value))
        elif key == "user_id" and value:
            user_ids.add(str(value))

    walk(filters)
    tenant = sorted(user_ids)[0] if user_ids else None
    return (sorted(filenames) or None, sorted(sections) or None, tenant)
