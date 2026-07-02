"""Metadata schema constants for Chroma / PostgreSQL."""

from __future__ import annotations

# Document-level keys (PostgreSQL JSONB + API)
DOCUMENT_METADATA_KEYS: frozenset[str] = frozenset(
    {
        "file_name",
        "file_type",
        "mime_type",
        "file_size_bytes",
        "content_hash",
        "page_count",
        "char_count",
        "word_count",
        "document_title",
        "summary",
        "keywords",
        "language_hint",
        "ingested_at",
    }
)

# Chunk-level keys stored in Chroma (filterable / retrievable)
CHUNK_METADATA_KEYS: frozenset[str] = frozenset(
    {
        "file_name",
        "file_type",
        "content_hash",
        "user_id",
        "chunk_index",
        "total_chunks",
        "page_label",
        "section_title",
        "document_title",
        "keywords",
        "char_count",
        "word_count",
        "ingested_at",
    }
)

# Reserved for Phase 2+ query routing / hybrid retrieval
ROUTING_METADATA_KEYS: frozenset[str] = frozenset(
    {
        "file_type",
        "section_title",
        "keywords",
        "document_title",
    }
)
