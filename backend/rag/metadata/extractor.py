"""Extract document-level metadata from loaded content."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from backend.config import settings
from backend.rag.types import DocumentMetadata, LoadedDocument

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "with",
        "by",
        "from",
        "as",
        "is",
        "was",
        "are",
        "were",
        "been",
        "be",
        "have",
        "has",
        "had",
        "do",
        "does",
        "did",
        "will",
        "would",
        "could",
        "should",
        "may",
        "might",
        "must",
        "shall",
        "can",
        "this",
        "that",
        "these",
        "those",
        "it",
        "its",
        "they",
        "them",
        "their",
        "we",
        "our",
        "you",
        "your",
        "he",
        "she",
        "his",
        "her",
    }
)

_WORD_RE = re.compile(r"[a-zA-Z]{3,}")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _humanize_filename(file_name: str) -> str:
    stem = file_name.rsplit(".", 1)[0] if "." in file_name else file_name
    cleaned = re.sub(r"[_\-]+", " ", stem)
    return cleaned.strip().title() or file_name


def _extract_title(loaded: LoadedDocument) -> str:
    for page in loaded.pages:
        if page.section_title:
            return page.section_title
    first_line = loaded.raw_text.split("\n", 1)[0].strip()
    if first_line.startswith("#"):
        return first_line.lstrip("#").strip()
    if 3 <= len(first_line) <= 120:
        return first_line
    return _humanize_filename(loaded.file_name)


def _extract_keywords(text: str, *, limit: int = 12) -> list[str]:
    words = _WORD_RE.findall(text.lower())
    freq: dict[str, int] = {}
    for word in words:
        if word in _STOPWORDS or len(word) < 4:
            continue
        freq[word] = freq.get(word, 0) + 1
    ranked = sorted(freq.items(), key=lambda item: (-item[1], item[0]))
    return [word for word, _ in ranked[:limit]]


def _extractive_summary(text: str, *, max_chars: int | None = None) -> str:
    limit = max_chars or settings.ingestion_summary_max_chars
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paragraphs:
        return text[:limit].strip()
    summary = paragraphs[0]
    if len(summary) < limit and len(paragraphs) > 1:
        summary = f"{summary} {paragraphs[1]}"
    return summary[:limit].strip()


def _detect_language_hint(text: str) -> str:
    sample = text[:2000]
    ascii_letters = sum(1 for c in sample if c.isascii() and c.isalpha())
    total_alpha = sum(1 for c in sample if c.isalpha())
    if total_alpha == 0:
        return "unknown"
    if ascii_letters / total_alpha > 0.85:
        return "en"
    return "mixed"


def extract_document_metadata(loaded: LoadedDocument) -> DocumentMetadata:
    """Build structured document-level metadata from a LoadedDocument."""
    title = _extract_title(loaded)
    keywords = _extract_keywords(loaded.raw_text)
    summary = _extractive_summary(loaded.raw_text)

    return DocumentMetadata(
        file_name=loaded.file_name,
        file_type=loaded.file_type,
        mime_type=loaded.mime_type,
        file_size_bytes=loaded.file_size_bytes,
        content_hash=loaded.content_hash,
        page_count=loaded.page_count,
        char_count=loaded.char_count,
        word_count=loaded.word_count,
        document_title=title,
        summary=summary,
        keywords=keywords,
        language_hint=_detect_language_hint(loaded.raw_text),
        ingested_at=_utc_now_iso(),
    )
