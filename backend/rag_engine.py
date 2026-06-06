"""LlamaIndex RAG orchestration backed by Gemini + persistent ChromaDB.

Responsibilities
----------------
1. Configure the global LlamaIndex ``Settings`` with the Gemini LLM and Gemini
   embedding model (Google GenAI integration).
2. Apply an explicit chunking strategy (``SentenceSplitter``, size 512 / overlap 50).
3. Persist vector embeddings to a local ChromaDB instance so the index survives
   process restarts.
4. Expose a thread-safe :class:`RAGEngine` with ``ingest_file`` and ``query``.

The engine is intentionally framework-agnostic at its boundaries: it accepts a
file path and returns plain Python data structures, which keeps the FastAPI
layer (and the evaluation harness) cleanly decoupled from LlamaIndex internals.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, TypeVar

from backend.config import settings

logger = logging.getLogger("llmops.rag_engine")
logging.basicConfig(level=logging.INFO)

T = TypeVar("T")


# ---------------------------------------------------------------------------
# Rate-limit / quota resilience
# ---------------------------------------------------------------------------
def _is_rate_limit_error(exc: BaseException) -> bool:
    """Heuristically detect a Gemini 429 / quota / rate-limit error.

    The legacy ``google-generativeai`` SDK raises
    ``google.api_core.exceptions.ResourceExhausted`` (HTTP 429), but the exact
    type can vary across versions, so we also match on the message text.
    """
    name = type(exc).__name__.lower()
    if "resourceexhausted" in name or "ratelimit" in name or "toomanyrequests" in name:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in ("429", "quota", "rate limit", "rate-limit", "resource exhausted")
    )


def _retry_with_backoff(fn: Callable[[], T], *, what: str) -> T:
    """Run ``fn`` with exponential backoff on transient rate-limit errors.

    Non-rate-limit exceptions are raised immediately. Rate-limit errors are
    retried up to ``settings.embed_max_retries`` times, doubling the wait each
    attempt (capped at ``settings.embed_retry_max_delay``). This lets per-minute
    quota windows recover automatically instead of failing the whole request.
    """
    delay: float = max(0.5, settings.embed_retry_base_delay)
    last_exc: Optional[BaseException] = None

    for attempt in range(1, settings.embed_max_retries + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if not _is_rate_limit_error(exc) or attempt == settings.embed_max_retries:
                raise
            wait = min(delay, settings.embed_retry_max_delay)
            logger.warning(
                "%s hit a rate limit (attempt %d/%d). Backing off %.1fs then "
                "retrying. (%s)",
                what,
                attempt,
                settings.embed_max_retries,
                wait,
                exc,
            )
            time.sleep(wait)
            delay *= 2

    # Should be unreachable, but keeps type-checkers and logic airtight.
    assert last_exc is not None
    raise last_exc


# ---------------------------------------------------------------------------
# Document loading + extraction-quality guard
# ---------------------------------------------------------------------------
def _looks_like_garbage(text: str) -> bool:
    """Heuristic: True if extracted text looks like binary/garbled gibberish.

    Real prose is dominated by ASCII letters and contains plenty of spaces
    (~10-18%). When a PDF backend is missing (raw bytes read as text) or the file
    is scanned / has broken font encodings, extraction yields run-together exotic
    symbols with almost no spaces and few ASCII letters. We reject such output
    rather than embedding it and poisoning the index.
    """
    sample = (text or "").strip()[:4000]
    n = len(sample)
    if n < 20:
        return True

    spaces = sum(1 for c in sample if c in " \t\n\r")
    ascii_letters = sum(1 for c in sample if c.isascii() and c.isalpha())
    non_ascii = sum(1 for c in sample if ord(c) > 127)

    # Any one of these strongly indicates non-text / garbled extraction.
    if spaces / n < 0.05:            # words don't run together in real text
        return True
    if ascii_letters / n < 0.45:     # real prose is mostly latin letters
        return True
    if non_ascii / n > 0.25:         # mostly exotic glyphs => bad encoding
        return True
    return False


def _load_pdf_with_pymupdf(path: Path) -> List[Any]:
    """Extract a PDF into per-page LlamaIndex ``Document`` objects via PyMuPDF."""
    import fitz  # PyMuPDF
    from llama_index.core import Document

    documents: List[Any] = []
    with fitz.open(str(path)) as pdf:
        for page_index in range(pdf.page_count):
            text = pdf[page_index].get_text("text")
            if text and text.strip():
                documents.append(
                    Document(
                        text=text,
                        metadata={
                            "file_name": path.name,
                            "page_label": str(page_index + 1),
                        },
                    )
                )
    return documents


def _load_documents(path: Path) -> List[Any]:
    """Load a document into LlamaIndex ``Document`` objects with quality checks.

    PDFs are parsed with PyMuPDF (most reliable); everything else goes through
    ``SimpleDirectoryReader``. If extraction yields unreadable/garbled output we
    raise a clear error instead of poisoning the vector index with gibberish.
    """
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        try:
            docs = _load_pdf_with_pymupdf(path)
        except ImportError:
            logger.warning(
                "PyMuPDF (pymupdf) is not installed; falling back to the default "
                "reader. Install 'pymupdf' for reliable PDF extraction."
            )
            docs = []
        if docs:
            combined = "\n".join(getattr(d, "text", "") for d in docs)
            if _looks_like_garbage(combined):
                raise ValueError(
                    f"Extracted text from '{path.name}' is unreadable/garbled. The "
                    "PDF is likely scanned (image-only) or uses fonts without "
                    "proper text encoding. Run OCR on it (e.g. 'ocrmypdf') and "
                    "re-upload."
                )
            return docs

    from llama_index.core import SimpleDirectoryReader

    documents = SimpleDirectoryReader(input_files=[str(path)]).load_data()
    if not documents:
        raise ValueError(f"No extractable content found in {path.name}.")

    combined = "\n".join(getattr(d, "text", "") for d in documents)
    if _looks_like_garbage(combined):
        raise ValueError(
            f"Extracted text from '{path.name}' is unreadable/garbled. A PDF parser "
            "(pymupdf / pypdf) may be missing, or the file is scanned / encrypted. "
            "Install 'pymupdf' and re-upload, or OCR the document first."
        )
    return documents


# ---------------------------------------------------------------------------
# Lazy, version-tolerant imports
# ---------------------------------------------------------------------------
# Importing LlamaIndex / Chroma at module top level keeps things simple, but we
# wrap the model-construction in small helpers so that minor API differences
# between library versions do not break the engine.
def _build_llm() -> Any:
    """Construct the Gemini chat LLM, tolerating param-name differences."""
    from llama_index.llms.gemini import Gemini

    try:
        return Gemini(model=settings.llm_model, api_key=settings.google_api_key)
    except TypeError:
        # Older releases used ``model_name`` instead of ``model``.
        return Gemini(model_name=settings.llm_model, api_key=settings.google_api_key)


def _build_embed_model() -> Any:
    """Construct the Gemini embedding model, tolerating param-name differences.

    We set ``embed_batch_size`` so multiple chunks are embedded per API call,
    which dramatically reduces request volume (and thus 429s) during ingestion.
    """
    from llama_index.embeddings.gemini import GeminiEmbedding

    batch = max(1, settings.embed_batch_size)
    try:
        return GeminiEmbedding(
            model_name=settings.embedding_model,
            api_key=settings.google_api_key,
            embed_batch_size=batch,
        )
    except TypeError:
        try:
            return GeminiEmbedding(
                model=settings.embedding_model,
                api_key=settings.google_api_key,
                embed_batch_size=batch,
            )
        except TypeError:
            # Last resort: construct without the batch kwarg.
            return GeminiEmbedding(
                model_name=settings.embedding_model,
                api_key=settings.google_api_key,
            )


class RAGEngine:
    """Thread-safe RAG engine wrapping a persistent LlamaIndex vector index."""

    def __init__(self) -> None:
        self._lock: threading.RLock = threading.RLock()
        self._index: Optional[Any] = None
        self._chroma_collection: Optional[Any] = None
        self._initialized: bool = False
        self._ingested_files: List[str] = []

    # -- bootstrap ---------------------------------------------------------
    def initialize(self) -> None:
        """Configure LlamaIndex globals and (re)attach to the Chroma store.

        Safe to call repeatedly; the heavy lifting runs only once.
        """
        with self._lock:
            if self._initialized:
                return

            settings.validate_credentials()
            settings.ensure_directories()

            from chromadb import PersistentClient
            from llama_index.core import Settings as LISettings
            from llama_index.core import StorageContext, VectorStoreIndex
            from llama_index.core.node_parser import SentenceSplitter
            from llama_index.vector_stores.chroma import ChromaVectorStore

            # 1) Wire Gemini models + chunking into the global LlamaIndex config.
            LISettings.llm = _build_llm()
            LISettings.embed_model = _build_embed_model()
            LISettings.node_parser = SentenceSplitter(
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )
            LISettings.chunk_size = settings.chunk_size
            LISettings.chunk_overlap = settings.chunk_overlap

            # 2) Persistent Chroma client + collection.
            client = PersistentClient(path=str(settings.chroma_path))
            self._chroma_collection = client.get_or_create_collection(
                name=settings.chroma_collection
            )
            vector_store = ChromaVectorStore(
                chroma_collection=self._chroma_collection
            )
            storage_context = StorageContext.from_defaults(vector_store=vector_store)

            # 3) Rehydrate an index from any vectors already persisted on disk.
            try:
                existing = self._chroma_collection.count()
            except Exception:  # noqa: BLE001
                existing = 0

            if existing and existing > 0:
                self._index = VectorStoreIndex.from_vector_store(
                    vector_store=vector_store,
                    storage_context=storage_context,
                )
                logger.info(
                    "Rehydrated existing Chroma index ('%s') with %d nodes.",
                    settings.chroma_collection,
                    existing,
                )
            else:
                # Empty index ready to receive documents on first upload.
                self._index = VectorStoreIndex.from_documents(
                    documents=[],
                    storage_context=storage_context,
                )
                logger.info(
                    "Initialized empty Chroma index ('%s').",
                    settings.chroma_collection,
                )

            self._storage_context = storage_context
            self._initialized = True

    # -- ingestion ---------------------------------------------------------
    def ingest_file(self, file_path: str) -> Dict[str, Any]:
        """Parse, chunk, embed, and persist a single document.

        Parameters
        ----------
        file_path:
            Absolute or relative path to a document (PDF, txt, md, etc.).

        Returns
        -------
        Dict[str, Any]
            Summary of the ingestion (filename, node count, total nodes).
        """
        path = Path(file_path).expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"File to ingest does not exist: {path}")

        with self._lock:
            self.initialize()

            from llama_index.core.node_parser import SentenceSplitter

            # Robust extraction: PyMuPDF for PDFs + a guard that refuses to index
            # garbled/binary output (e.g. when a PDF parser is missing).
            documents = _load_documents(path)

            # Explicit chunking (size 512 / overlap 50) into nodes.
            splitter = SentenceSplitter(
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )
            nodes = splitter.get_nodes_from_documents(documents)

            # Insert nodes in rate-limit-friendly batches. Each batch's embedding
            # call is retried with exponential backoff on 429 / quota errors, and
            # we pause briefly between batches to stay under per-minute quotas.
            assert self._index is not None  # for type-checkers
            self._insert_nodes_resilient(nodes)

            self._ingested_files.append(path.name)
            total_nodes = self._safe_count()

            logger.info(
                "Ingested '%s': %d new chunks (collection total: %d).",
                path.name,
                len(nodes),
                total_nodes,
            )
            return {
                "filename": path.name,
                "chunks_added": len(nodes),
                "total_chunks": total_nodes,
                "chunk_size": settings.chunk_size,
                "chunk_overlap": settings.chunk_overlap,
            }

    def _insert_nodes_resilient(self, nodes: List[Any]) -> None:
        """Embed + persist nodes in batches, retrying on rate-limit errors.

        Splitting the work into batches (``EMBED_BATCH_SIZE``) with a short pause
        between them keeps ingestion under Gemini's per-minute quota, while the
        per-batch exponential backoff lets any transient 429 recover instead of
        aborting the whole upload.
        """
        assert self._index is not None
        batch_size = max(1, settings.embed_batch_size)
        total = len(nodes)
        if total == 0:
            return

        for start in range(0, total, batch_size):
            batch = nodes[start : start + batch_size]
            batch_no = (start // batch_size) + 1
            _retry_with_backoff(
                lambda b=batch: self._index.insert_nodes(b),
                what=f"Embedding batch {batch_no} ({len(batch)} chunks)",
            )
            logger.info(
                "Embedded batch %d (%d/%d chunks persisted).",
                batch_no,
                min(start + batch_size, total),
                total,
            )
            # Gentle inter-batch pacing (skip after the final batch).
            if start + batch_size < total and settings.embed_batch_delay > 0:
                time.sleep(settings.embed_batch_delay)

    # -- querying ----------------------------------------------------------
    def query(
        self, question: str, top_k: int | None = None
    ) -> Dict[str, Any]:
        """Run a retrieval-augmented query and return answer + source contexts.

        Returns a structured dict so callers (FastAPI, Ragas) can use whichever
        fields they need. The ``contexts`` list is essential for faithfulness
        evaluation.
        """
        if not question or not question.strip():
            raise ValueError("Query string must not be empty.")

        with self._lock:
            self.initialize()

            if self._safe_count() == 0:
                return {
                    "answer": (
                        "No documents have been indexed yet. Please upload a "
                        "document before asking questions."
                    ),
                    "contexts": [],
                    "source_count": 0,
                }

            assert self._index is not None
            effective_top_k = top_k if top_k is not None else settings.top_k_retrieval
            query_engine = self._index.as_query_engine(
                similarity_top_k=effective_top_k
            )
            # Retrieval embeds the query and generation calls the LLM -- both can
            # hit 429s, so guard the whole call with the same backoff policy.
            response = _retry_with_backoff(
                lambda: query_engine.query(question),
                what="Query (retrieval + generation)",
            )

        answer = str(getattr(response, "response", response)).strip()
        contexts = self._extract_contexts(response)

        return {
            "answer": answer or "I could not find an answer in the indexed documents.",
            "contexts": contexts,
            "source_count": len(contexts),
        }

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _extract_contexts(response: Any) -> List[str]:
        """Pull the retrieved source-node texts out of a LlamaIndex response."""
        contexts: List[str] = []
        source_nodes = getattr(response, "source_nodes", None) or []
        for node in source_nodes:
            try:
                text = node.node.get_content()
            except Exception:  # noqa: BLE001
                text = getattr(node, "text", "") or str(node)
            if text:
                contexts.append(text)
        return contexts

    def _safe_count(self) -> int:
        if self._chroma_collection is None:
            return 0
        try:
            return int(self._chroma_collection.count())
        except Exception:  # noqa: BLE001
            return 0

    # -- introspection -----------------------------------------------------
    def status(self) -> Dict[str, Any]:
        """Return a lightweight health/status snapshot for the API layer."""
        return {
            "initialized": self._initialized,
            "indexed_chunks": self._safe_count(),
            "ingested_files": list(self._ingested_files),
            "llm_model": settings.llm_model,
            "embedding_model": settings.embedding_model,
            "chroma_collection": settings.chroma_collection,
        }

    def list_documents(self) -> List[Dict[str, Any]]:
        """List every distinct source document persisted in the Chroma index.

        Unlike ``status()['ingested_files']`` (an in-memory, per-process list
        that resets on restart), this reads the persisted node metadata directly
        from ChromaDB, so it reflects everything indexed across *all* sessions.

        Returns
        -------
        List[Dict[str, Any]]
            One entry per distinct ``file_name`` with its chunk count, sorted by
            filename. Empty when nothing has been indexed.
        """
        with self._lock:
            self.initialize()

            if self._chroma_collection is None:
                return []

            try:
                records = self._chroma_collection.get(include=["metadatas"])
            except Exception:  # noqa: BLE001
                logger.exception("Failed to read document metadata from Chroma.")
                return []

            metadatas = (records or {}).get("metadatas") or []
            counts: Dict[str, int] = {}
            for meta in metadatas:
                if not isinstance(meta, dict):
                    continue
                name = meta.get("file_name") or "unknown"
                counts[name] = counts.get(name, 0) + 1

            return [
                {"file_name": name, "chunks": count}
                for name, count in sorted(counts.items())
            ]


# Module-level singleton engine shared across FastAPI requests.
_engine: Optional[RAGEngine] = None
_engine_lock = threading.Lock()


def get_engine() -> RAGEngine:
    """Return the process-wide :class:`RAGEngine` singleton (lazily created)."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = RAGEngine()
    return _engine
