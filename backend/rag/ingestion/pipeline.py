"""Ingestion + metadata orchestration (Phase 1 pipeline)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.rag.ingestion.chunking import chunk_documents
from backend.rag.ingestion.loader import compute_content_hash, load_document, to_llamaindex_documents
from backend.rag.ingestion.validator import validate_loaded_document
from backend.rag.metadata.enricher import enrich_nodes
from backend.rag.metadata.extractor import extract_document_metadata
from backend.rag.types import DocumentMetadata, LoadedDocument

logger = logging.getLogger("llmops.rag.ingestion.pipeline")


@dataclass(slots=True)
class IngestionResult:
    """Output of the Phase 1 ingestion pipeline."""

    nodes: list[Any]
    loaded: LoadedDocument
    document_metadata: DocumentMetadata
    content_hash: str

    @property
    def chunk_count(self) -> int:
        return len(self.nodes)


class IngestionPipeline:
    """Phase 1: load → validate → extract metadata → chunk → enrich."""

    def run(
        self,
        file_path: str | Path,
        *,
        user_id: str,
        content_hash: str | None = None,
    ) -> IngestionResult:
        path = Path(file_path).expanduser().resolve()
        digest = content_hash or compute_content_hash(path)

        logger.info("Phase 1 ingestion: loading '%s'", path.name)
        loaded = load_document(path, content_hash=digest)

        logger.debug("Validating text quality for '%s'", path.name)
        validate_loaded_document(loaded)

        logger.debug("Extracting document metadata for '%s'", path.name)
        doc_meta = extract_document_metadata(loaded)

        li_documents = to_llamaindex_documents(loaded)
        nodes = chunk_documents(li_documents, loaded)
        nodes = enrich_nodes(nodes, doc_meta=doc_meta, user_id=user_id)

        logger.info(
            "Phase 1 complete for '%s': %d chunks, title=%r, keywords=%s",
            path.name,
            len(nodes),
            doc_meta.document_title,
            doc_meta.keywords[:5],
        )

        return IngestionResult(
            nodes=nodes,
            loaded=loaded,
            document_metadata=doc_meta,
            content_hash=digest,
        )
