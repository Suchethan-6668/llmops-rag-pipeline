"""Text quality validation for ingested documents."""

from __future__ import annotations

from backend.rag.types import LoadedDocument


def looks_like_garbage(text: str) -> bool:
    """Heuristic: detect scanned/encrypted PDFs or binary garbage."""
    sample = (text or "").strip()[:4000]
    n = len(sample)
    if n < 20:
        return True

    spaces = sum(1 for c in sample if c in " \t\n\r")
    ascii_letters = sum(1 for c in sample if c.isascii() and c.isalpha())
    non_ascii = sum(1 for c in sample if ord(c) > 127)

    if spaces / n < 0.05:
        return True
    if ascii_letters / n < 0.45:
        return True
    if non_ascii / n > 0.25:
        return True
    return False


def validate_loaded_document(loaded: LoadedDocument) -> None:
    """Raise ValueError if extracted text is unreadable."""
    if looks_like_garbage(loaded.raw_text):
        raise ValueError(
            f"Extracted text from '{loaded.file_name}' is unreadable/garbled. "
            "A PDF parser (pymupdf / pypdf) may be missing, or the file is "
            "scanned / encrypted. Install 'pymupdf' and re-upload, or OCR the "
            "document first."
        )
