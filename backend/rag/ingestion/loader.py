"""Document loading: PDF (PyMuPDF), plain text, Markdown."""

from __future__ import annotations

import hashlib
import logging
import mimetypes
from pathlib import Path
from typing import Any

from backend.rag.types import LoadedDocument, LoadedPage

logger = logging.getLogger("llmops.rag.ingestion.loader")

_MIME_BY_SUFFIX: dict[str, str] = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
}


def compute_content_hash(path: Path) -> str:
    """Return the SHA-256 hex digest of a file's raw bytes (streamed)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _resolve_mime_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in _MIME_BY_SUFFIX:
        return _MIME_BY_SUFFIX[suffix]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _load_pdf_pages(path: Path) -> list[LoadedPage]:
    import fitz  # PyMuPDF

    pages: list[LoadedPage] = []
    with fitz.open(str(path)) as pdf:
        for page_index in range(pdf.page_count):
            text = pdf[page_index].get_text("text")
            if text and text.strip():
                pages.append(
                    LoadedPage(
                        text=text.strip(),
                        page_label=str(page_index + 1),
                    )
                )
    return pages


def _load_text_pages(path: Path) -> list[LoadedPage]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        return []
    return [LoadedPage(text=raw, page_label="1")]


def _load_markdown_pages(path: Path) -> list[LoadedPage]:
    """Split Markdown by top-level headings for section-aware metadata."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        return []

    pages: list[LoadedPage] = []
    current_title: str | None = None
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_lines, current_title
        body = "\n".join(current_lines).strip()
        if body:
            pages.append(
                LoadedPage(
                    text=body,
                    page_label=str(len(pages) + 1),
                    section_title=current_title,
                )
            )
        current_lines = []

    for line in raw.splitlines():
        if line.startswith("# ") and not line.startswith("##"):
            flush()
            current_title = line.lstrip("# ").strip() or None
        else:
            current_lines.append(line)

    flush()

    if not pages:
        return [LoadedPage(text=raw.strip(), page_label="1")]

    return pages


def _load_with_llamaindex_fallback(path: Path) -> list[LoadedPage]:
    from llama_index.core import SimpleDirectoryReader

    documents = SimpleDirectoryReader(input_files=[str(path)]).load_data()
    pages: list[LoadedPage] = []
    for idx, doc in enumerate(documents, start=1):
        text = getattr(doc, "text", "") or ""
        if not text.strip():
            continue
        meta = getattr(doc, "metadata", {}) or {}
        page_label = str(meta.get("page_label", idx))
        pages.append(LoadedPage(text=text.strip(), page_label=page_label))
    return pages


def load_document(path: Path, *, content_hash: str | None = None) -> LoadedDocument:
    """Load and normalize a file into a LoadedDocument."""
    resolved = path.expanduser().resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"File to ingest does not exist: {resolved}")

    suffix = resolved.suffix.lower()
    file_type = suffix.lstrip(".") or "unknown"
    mime_type = _resolve_mime_type(resolved)
    digest = content_hash or compute_content_hash(resolved)
    file_size = resolved.stat().st_size

    pages: list[LoadedPage] = []

    if suffix == ".pdf":
        try:
            pages = _load_pdf_pages(resolved)
        except ImportError:
            logger.warning(
                "PyMuPDF (pymupdf) is not installed; falling back to default reader."
            )
            pages = _load_with_llamaindex_fallback(resolved)
        if not pages:
            pages = _load_with_llamaindex_fallback(resolved)
    elif suffix == ".md":
        pages = _load_markdown_pages(resolved)
    elif suffix == ".txt":
        pages = _load_text_pages(resolved)
    else:
        pages = _load_with_llamaindex_fallback(resolved)

    if not pages:
        raise ValueError(f"No extractable content found in {resolved.name}.")

    raw_text = "\n\n".join(p.text for p in pages)

    return LoadedDocument(
        file_name=resolved.name,
        file_path=str(resolved),
        file_type=file_type,
        mime_type=mime_type,
        file_size_bytes=file_size,
        content_hash=digest,
        pages=pages,
        raw_text=raw_text,
    )


def to_llamaindex_documents(loaded: LoadedDocument) -> list[Any]:
    """Convert LoadedDocument pages to LlamaIndex Document objects."""
    from llama_index.core import Document

    documents: list[Any] = []
    for page in loaded.pages:
        meta: dict[str, Any] = {
            "file_name": loaded.file_name,
            "file_type": loaded.file_type,
            "page_label": page.page_label,
        }
        if page.section_title:
            meta["section_title"] = page.section_title
        meta.update(page.metadata)
        documents.append(Document(text=page.text, metadata=meta))
    return documents
