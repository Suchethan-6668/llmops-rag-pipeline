"""Metadata extraction and enrichment for indexed chunks."""

from backend.rag.metadata.enricher import enrich_nodes
from backend.rag.metadata.extractor import extract_document_metadata
from backend.rag.metadata.schema import (
    CHUNK_METADATA_KEYS,
    DOCUMENT_METADATA_KEYS,
    ROUTING_METADATA_KEYS,
)

__all__ = [
    "CHUNK_METADATA_KEYS",
    "DOCUMENT_METADATA_KEYS",
    "ROUTING_METADATA_KEYS",
    "enrich_nodes",
    "extract_document_metadata",
]
