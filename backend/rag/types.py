from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class QueryIntent(str, Enum):
    """Classified intent for query routing and transformation."""

    FACTUAL = "factual"
    SUMMARIZATION = "summarization"
    COMPARISON = "comparison"
    DEFINITION = "definition"
    LIST = "list"
    GENERAL = "general"
    CHITCHAT = "chitchat"
    OUT_OF_SCOPE = "out_of_scope"

    @property
    def skips_retrieval(self) -> bool:
        """Non-RAG intents answered without vector/BM25 search."""
        return self in {QueryIntent.CHITCHAT, QueryIntent.OUT_OF_SCOPE}


@dataclass(frozen=True, slots=True)
class LoadedPage:
    """A single page or logical section extracted during ingestion."""

    text: str
    page_label: str
    section_title: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LoadedDocument:
    """Normalized output of the document loader."""

    file_name: str
    file_path: str
    file_type: str
    mime_type: str
    file_size_bytes: int
    content_hash: str
    pages: list[LoadedPage]
    raw_text: str

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def char_count(self) -> int:
        return len(self.raw_text)

    @property
    def word_count(self) -> int:
        return len(self.raw_text.split())


@dataclass(slots=True)
class ChunkMetadata:
    """Chunk-level metadata stored in Chroma / LlamaIndex nodes."""

    file_name: str
    file_type: str
    content_hash: str
    user_id: str
    chunk_index: int
    total_chunks: int
    page_label: str | None = None
    section_title: str | None = None
    document_title: str | None = None
    keywords: list[str] = field(default_factory=list)
    char_count: int = 0
    word_count: int = 0
    ingested_at: str = ""

    def to_flat_dict(self) -> dict[str, Any]:
        """Flatten for Chroma (lists → comma-separated strings)."""
        return {
            "file_name": self.file_name,
            "file_type": self.file_type,
            "content_hash": self.content_hash,
            "user_id": self.user_id,
            "chunk_index": self.chunk_index,
            "total_chunks": self.total_chunks,
            "page_label": self.page_label or "",
            "section_title": self.section_title or "",
            "document_title": self.document_title or "",
            "keywords": ",".join(self.keywords[:10]),
            "char_count": self.char_count,
            "word_count": self.word_count,
            "ingested_at": self.ingested_at,
        }


@dataclass(slots=True)
class DocumentMetadata:
    """Document-level metadata persisted in PostgreSQL and propagated to chunks."""

    file_name: str
    file_type: str
    mime_type: str
    file_size_bytes: int
    content_hash: str
    page_count: int
    char_count: int
    word_count: int
    document_title: str
    summary: str
    keywords: list[str] = field(default_factory=list)
    language_hint: str = "en"
    ingested_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_name": self.file_name,
            "file_type": self.file_type,
            "mime_type": self.mime_type,
            "file_size_bytes": self.file_size_bytes,
            "content_hash": self.content_hash,
            "page_count": self.page_count,
            "char_count": self.char_count,
            "word_count": self.word_count,
            "document_title": self.document_title,
            "summary": self.summary,
            "keywords": self.keywords,
            "language_hint": self.language_hint,
            "ingested_at": self.ingested_at,
        }


@dataclass(frozen=True, slots=True)
class DocumentCatalogEntry:
    """Indexed document summary used for query routing."""

    file_name: str
    document_title: str
    keywords: tuple[str, ...]
    file_type: str
    section_titles: tuple[str, ...] = ()


@dataclass(slots=True)
class QueryUnderstanding:
    """Output of Step 3: query understanding."""

    original_query: str
    intent: QueryIntent
    keywords: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    requires_broad_search: bool = False
    method: str = "rule_based"

    @property
    def skips_retrieval(self) -> bool:
        return self.intent.skips_retrieval


@dataclass(slots=True)
class QueryTransformation:
    """Output of Step 4: query transformation."""

    retrieval_queries: list[str] = field(default_factory=list)
    hyde_passage: str | None = None
    method: str = "multi_query"


@dataclass(slots=True)
class RouteDecision:
    """Output of Step 5: query routing."""

    target_filenames: list[str] = field(default_factory=list)
    target_sections: list[str] = field(default_factory=list)
    search_all: bool = True
    confidence: float = 0.0
    reason: str = ""


@dataclass(slots=True)
class QueryPipelineResult:
    """Combined output of the Phase 2 query pipeline."""

    understanding: QueryUnderstanding
    transformation: QueryTransformation
    routing: RouteDecision

    def to_trace_dict(self) -> dict[str, Any]:
        return {
            "intent": self.understanding.intent.value,
            "skips_retrieval": self.understanding.skips_retrieval,
            "keywords": self.understanding.keywords,
            "entities": self.understanding.entities,
            "understanding_method": self.understanding.method,
            "retrieval_queries": self.transformation.retrieval_queries,
            "hyde_enabled": self.transformation.hyde_passage is not None,
            "routed_filenames": self.routing.target_filenames,
            "routed_sections": self.routing.target_sections,
            "search_all": self.routing.search_all,
            "routing_confidence": self.routing.confidence,
            "routing_reason": self.routing.reason,
        }
