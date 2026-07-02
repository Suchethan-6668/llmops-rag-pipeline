"""Build a document catalog from Chroma chunk metadata for query routing."""

from __future__ import annotations

import logging
from typing import Any

from backend.rag.types import DocumentCatalogEntry

logger = logging.getLogger("llmops.rag.query.catalog")


def _parse_keywords(raw: Any) -> tuple[str, ...]:
    if isinstance(raw, list):
        return tuple(str(k).strip() for k in raw if str(k).strip())
    if isinstance(raw, str) and raw.strip():
        return tuple(k.strip() for k in raw.split(",") if k.strip())
    return ()


def build_catalog_from_chroma(chroma_collection: Any | None) -> list[DocumentCatalogEntry]:
    """Aggregate unique documents and their metadata from a Chroma collection."""
    if chroma_collection is None:
        return []

    try:
        records = chroma_collection.get(include=["metadatas"])
    except Exception:  # noqa: BLE001
        logger.exception("Failed to read catalog from Chroma.")
        return []

    metadatas = (records or {}).get("metadatas") or []
    by_file: dict[str, dict[str, Any]] = {}

    for meta in metadatas:
        if not isinstance(meta, dict):
            continue
        file_name = meta.get("file_name")
        if not file_name or not isinstance(file_name, str):
            continue

        bucket = by_file.setdefault(
            file_name,
            {
                "document_title": "",
                "keywords": set(),
                "file_type": "",
                "section_titles": set(),
            },
        )

        title = meta.get("document_title")
        if title and isinstance(title, str):
            bucket["document_title"] = title

        file_type = meta.get("file_type")
        if file_type and isinstance(file_type, str):
            bucket["file_type"] = file_type

        for kw in _parse_keywords(meta.get("keywords")):
            bucket["keywords"].add(kw)

        section = meta.get("section_title")
        if section and isinstance(section, str) and section.strip():
            bucket["section_titles"].add(section.strip())

    catalog: list[DocumentCatalogEntry] = []
    for file_name, data in sorted(by_file.items()):
        catalog.append(
            DocumentCatalogEntry(
                file_name=file_name,
                document_title=data["document_title"] or file_name,
                keywords=tuple(sorted(data["keywords"])),
                file_type=data["file_type"] or "unknown",
                section_titles=tuple(sorted(data["section_titles"])),
            )
        )

    return catalog
