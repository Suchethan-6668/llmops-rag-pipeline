"""Step 5: Query routing — select target documents/sections from metadata."""

from __future__ import annotations

import logging
import re

from backend.config import settings
from backend.rag.types import DocumentCatalogEntry, QueryUnderstanding, RouteDecision

logger = logging.getLogger("llmops.rag.query.routing")

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def _score_document(
    entry: DocumentCatalogEntry,
    query_tokens: set[str],
    entities: list[str],
) -> float:
    if not query_tokens:
        return 0.0

    title_tokens = _tokenize(entry.document_title)
    keyword_tokens = _tokenize(" ".join(entry.keywords))
    filename_tokens = _tokenize(entry.file_name.replace("_", " ").replace("-", " "))
    section_tokens: set[str] = set()
    for section in entry.section_titles:
        section_tokens |= _tokenize(section)

    title_overlap = len(query_tokens & title_tokens) / max(len(query_tokens), 1)
    keyword_overlap = len(query_tokens & keyword_tokens) / max(len(query_tokens), 1)
    filename_overlap = len(query_tokens & filename_tokens) / max(len(query_tokens), 1)
    section_overlap = len(query_tokens & section_tokens) / max(len(query_tokens), 1)

    score = (
        0.35 * title_overlap
        + 0.30 * keyword_overlap
        + 0.20 * filename_overlap
        + 0.15 * section_overlap
    )

    for entity in entities:
        entity_lower = entity.lower()
        if entity_lower in entry.document_title.lower():
            score += 0.25
        if entity_lower in entry.file_name.lower():
            score += 0.15
        if any(entity_lower in kw.lower() for kw in entry.keywords):
            score += 0.10

    return min(score, 1.0)


def _match_sections(
    catalog: list[DocumentCatalogEntry],
    target_filenames: list[str],
    query_tokens: set[str],
) -> list[str]:
    sections: list[str] = []
    filename_set = set(target_filenames)
    for entry in catalog:
        if entry.file_name not in filename_set:
            continue
        for section in entry.section_titles:
            section_tokens = _tokenize(section)
            if query_tokens & section_tokens:
                sections.append(section)
    return sections[:5]


def route_query(
    understanding: QueryUnderstanding,
    catalog: list[DocumentCatalogEntry],
    *,
    user_selected_filenames: list[str] | None = None,
) -> RouteDecision:
    """Route a query to the most relevant documents using Phase 1 metadata."""
    if understanding.skips_retrieval:
        return RouteDecision(
            search_all=False,
            confidence=1.0,
            reason=f"non_rag_intent:{understanding.intent.value}",
        )

    if user_selected_filenames:
        names = sorted({n.strip() for n in user_selected_filenames if n and n.strip()})
        return RouteDecision(
            target_filenames=names,
            search_all=False,
            confidence=1.0,
            reason="user_selected_documents",
        )

    if not settings.query_routing_enabled or not catalog:
        return RouteDecision(
            search_all=True,
            confidence=0.0,
            reason="routing_disabled_or_empty_catalog",
        )

    if understanding.requires_broad_search:
        return RouteDecision(
            search_all=True,
            confidence=0.0,
            reason=f"broad_search_intent:{understanding.intent.value}",
        )

    query_tokens = _tokenize(understanding.original_query)
    query_tokens |= set(understanding.keywords)
    for entity in understanding.entities:
        query_tokens |= _tokenize(entity)

    scored = [
        (entry, _score_document(entry, query_tokens, understanding.entities))
        for entry in catalog
    ]
    scored.sort(key=lambda item: item[1], reverse=True)

    min_score = settings.query_routing_min_score
    max_docs = settings.query_routing_max_documents
    candidates = [(entry, score) for entry, score in scored if score >= min_score]

    if not candidates:
        return RouteDecision(
            search_all=True,
            confidence=0.0,
            reason="no_document_met_routing_threshold",
        )

    top_score = candidates[0][1]
    selected = [entry.file_name for entry, _ in candidates[:max_docs]]
    sections = _match_sections(catalog, selected, query_tokens)

    logger.info(
        "Routed query to %d document(s) (confidence=%.2f): %s",
        len(selected),
        top_score,
        selected,
    )

    return RouteDecision(
        target_filenames=selected,
        target_sections=sections,
        search_all=False,
        confidence=top_score,
        reason="metadata_keyword_match",
    )
