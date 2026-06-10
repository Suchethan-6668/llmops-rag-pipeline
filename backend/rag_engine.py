from __future__ import annotations

import hashlib
import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeVar

from backend.config import settings

logger = logging.getLogger("llmops.rag_engine")

T = TypeVar("T")


def _is_rate_limit_error(exc: BaseException) -> bool:
    name = type(exc).__name__.lower()
    if "resourceexhausted" in name or "ratelimit" in name or "toomanyrequests" in name:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in ("429", "quota", "rate limit", "rate-limit", "resource exhausted")
    )


def _retry_with_backoff(fn: Callable[[], T], *, what: str) -> T:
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

    assert last_exc is not None
    raise last_exc


def _looks_like_garbage(text: str) -> bool:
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


def _load_pdf_with_pymupdf(path: Path) -> List[Any]:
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


def _compute_file_hash(path: Path) -> str:
    """Return the SHA-256 hex digest of a file's raw bytes (streamed)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _build_llm() -> Any:
    from llama_index.llms.gemini import Gemini

    try:
        return Gemini(model=settings.llm_model, api_key=settings.google_api_key)
    except TypeError:
        return Gemini(model_name=settings.llm_model, api_key=settings.google_api_key)


def _build_embed_model() -> Any:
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
            return GeminiEmbedding(
                model_name=settings.embedding_model,
                api_key=settings.google_api_key,
            )


class RAGEngine:
    def __init__(self) -> None:
        self._lock: threading.RLock = threading.RLock()
        self._indexes: Dict[str, Any] = {}
        self._chroma_collections: Dict[str, Any] = {}
        self._initialized_users: set[str] = set()
        self._globals_configured: bool = False

    def warmup(self) -> None:
        settings.validate_credentials()
        settings.ensure_directories()

    def _configure_globals(self) -> None:
        if self._globals_configured:
            return
        from llama_index.core import Settings as LISettings
        from llama_index.core.node_parser import SentenceSplitter

        LISettings.llm = _build_llm()
        LISettings.embed_model = _build_embed_model()
        LISettings.node_parser = SentenceSplitter(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        LISettings.chunk_size = settings.chunk_size
        LISettings.chunk_overlap = settings.chunk_overlap
        self._globals_configured = True

    def initialize(self, user_id: str) -> None:
        with self._lock:
            if user_id in self._initialized_users:
                return

            self._configure_globals()

            from chromadb import PersistentClient
            from llama_index.core import StorageContext, VectorStoreIndex
            from llama_index.vector_stores.chroma import ChromaVectorStore

            collection_name = settings.user_chroma_collection(user_id)
            client = PersistentClient(path=str(settings.chroma_path))
            chroma_collection = client.get_or_create_collection(name=collection_name)
            vector_store = ChromaVectorStore(chroma_collection=chroma_collection)
            storage_context = StorageContext.from_defaults(vector_store=vector_store)

            try:
                existing = chroma_collection.count()
            except Exception:  # noqa: BLE001
                existing = 0

            if existing > 0:
                index = VectorStoreIndex.from_vector_store(
                    vector_store=vector_store,
                    storage_context=storage_context,
                )
                logger.debug(
                    "Rehydrated Chroma index '%s' with %d nodes.",
                    collection_name,
                    existing,
                )
            else:
                index = VectorStoreIndex.from_documents(
                    documents=[],
                    storage_context=storage_context,
                )
                logger.debug("Initialized empty Chroma index '%s'.", collection_name)

            self._indexes[user_id] = index
            self._chroma_collections[user_id] = chroma_collection
            self._initialized_users.add(user_id)

    def _get_index(self, user_id: str) -> tuple[Any, Any]:
        self.initialize(user_id)
        return self._indexes[user_id], self._chroma_collections[user_id]

    def ingest_file(
        self,
        file_path: str,
        user_id: str,
        *,
        force: bool = False,
    ) -> Dict[str, Any]:
        path = Path(file_path).expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"File to ingest does not exist: {path}")

        with self._lock:
            index, chroma_collection = self._get_index(user_id)

            from llama_index.core.node_parser import SentenceSplitter

            content_hash = _compute_file_hash(path)
            name_to_hash, hash_to_names = self._index_signature(chroma_collection)

            existing_hash = name_to_hash.get(path.name)
            name_exists = path.name in name_to_hash

            if name_exists and existing_hash == content_hash:
                logger.info(
                    "Skipped '%s': identical content already indexed (unchanged).",
                    path.name,
                )
                return {
                    "filename": path.name,
                    "status": "unchanged",
                    "indexed": True,
                    "chunks_added": 0,
                    "chunks_removed": 0,
                    "replaced": False,
                    "duplicate_of": [],
                    "total_chunks": self._safe_count(chroma_collection),
                    "chunk_size": settings.chunk_size,
                    "chunk_overlap": settings.chunk_overlap,
                    "content_hash": content_hash,
                }

            duplicate_of = sorted(
                n for n in hash_to_names.get(content_hash, set()) if n != path.name
            )

            if duplicate_of and not name_exists and not force:
                logger.info(
                    "Holding '%s': content duplicates %s (awaiting confirmation).",
                    path.name,
                    duplicate_of,
                )
                return {
                    "filename": path.name,
                    "status": "duplicate",
                    "indexed": False,
                    "chunks_added": 0,
                    "chunks_removed": 0,
                    "replaced": False,
                    "duplicate_of": duplicate_of,
                    "total_chunks": self._safe_count(chroma_collection),
                    "chunk_size": settings.chunk_size,
                    "chunk_overlap": settings.chunk_overlap,
                    "content_hash": content_hash,
                }

            documents = _load_documents(path)

            removed = 0
            if name_exists:
                removed = self._delete_nodes_for_file(chroma_collection, path.name)
                logger.info(
                    "Replacing '%s': removed %d existing chunk(s) before re-index.",
                    path.name,
                    removed,
                )
            replaced = removed > 0

            splitter = SentenceSplitter(
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )
            nodes = splitter.get_nodes_from_documents(documents)
            for node in nodes:
                try:
                    node.metadata["content_hash"] = content_hash
                    node.metadata.setdefault("file_name", path.name)
                except Exception:  # noqa: BLE001
                    pass

            self._insert_nodes_resilient(nodes, index)
            total_nodes = self._safe_count(chroma_collection)

            status = "reindexed" if replaced else "indexed"
            logger.info(
                "Ingested '%s' (%s) for user %s: %d new chunks (%d total in collection).%s",
                path.name,
                status,
                user_id,
                len(nodes),
                total_nodes,
                f" Duplicate content of: {duplicate_of}." if duplicate_of else "",
            )
            return {
                "filename": path.name,
                "status": status,
                "indexed": True,
                "chunks_added": len(nodes),
                "chunks_removed": removed,
                "replaced": replaced,
                "duplicate_of": duplicate_of,
                "total_chunks": total_nodes,
                "chunk_size": settings.chunk_size,
                "chunk_overlap": settings.chunk_overlap,
                "content_hash": content_hash,
            }

    def _index_signature(
        self,
        chroma_collection: Any,
    ) -> Tuple[Dict[str, Optional[str]], Dict[str, set]]:
        name_to_hash: Dict[str, Optional[str]] = {}
        hash_to_names: Dict[str, set] = {}

        if chroma_collection is None:
            return name_to_hash, hash_to_names

        try:
            records = chroma_collection.get(include=["metadatas"])
        except Exception:  # noqa: BLE001
            logger.exception("Failed to read index signature from Chroma.")
            return name_to_hash, hash_to_names

        for meta in (records or {}).get("metadatas") or []:
            if not isinstance(meta, dict):
                continue
            name = meta.get("file_name") or "unknown"
            chash = meta.get("content_hash")
            if name not in name_to_hash or (name_to_hash.get(name) is None and chash):
                name_to_hash[name] = chash
            if chash:
                hash_to_names.setdefault(chash, set()).add(name)

        return name_to_hash, hash_to_names

    def _delete_nodes_for_file(self, chroma_collection: Any, file_name: str) -> int:
        if chroma_collection is None:
            return 0
        try:
            before = int(chroma_collection.count())
            chroma_collection.delete(where={"file_name": file_name})
            after = int(chroma_collection.count())
        except Exception:  # noqa: BLE001
            logger.exception("Failed to delete chunks for '%s' from Chroma.", file_name)
            return 0
        return max(0, before - after)

    def _insert_nodes_resilient(self, nodes: List[Any], index: Any) -> None:
        assert index is not None
        batch_size = max(1, settings.embed_batch_size)
        total = len(nodes)
        if total == 0:
            return

        for start in range(0, total, batch_size):
            batch = nodes[start : start + batch_size]
            batch_no = (start // batch_size) + 1
            _retry_with_backoff(
                lambda b=batch: index.insert_nodes(b),
                what=f"Embedding batch {batch_no} ({len(batch)} chunks)",
            )
            logger.debug(
                "Embedded batch %d (%d/%d chunks).",
                batch_no,
                min(start + batch_size, total),
                total,
            )
            if start + batch_size < total and settings.embed_batch_delay > 0:
                time.sleep(settings.embed_batch_delay)

    def query(
        self,
        question: str,
        top_k: int | None = None,
        user_id: str | None = None,
        document_filenames: list[str] | None = None,
    ) -> Dict[str, Any]:
        if not user_id:
            raise ValueError("user_id is required for queries.")
        if not question or not question.strip():
            raise ValueError("Query string must not be empty.")

        with self._lock:
            index, chroma_collection = self._get_index(user_id)

            if self._safe_count(chroma_collection) == 0:
                return {
                    "answer": (
                        "No documents have been indexed yet. Please upload a "
                        "document before asking questions."
                    ),
                    "contexts": [],
                    "source_count": 0,
                }

            effective_top_k = top_k if top_k is not None else settings.top_k_retrieval
            filters = self._build_filename_filters(document_filenames)
            query_engine = index.as_query_engine(
                similarity_top_k=effective_top_k,
                filters=filters,
            )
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

    @staticmethod
    def _build_filename_filters(document_filenames: list[str] | None) -> Any | None:
        if not document_filenames:
            return None

        names = sorted({name.strip() for name in document_filenames if name and name.strip()})
        if not names:
            return None
        if len(names) == 1:
            from llama_index.core.vector_stores import (
                FilterOperator,
                MetadataFilter,
                MetadataFilters,
            )

            return MetadataFilters(
                filters=[
                    MetadataFilter(
                        key="file_name",
                        value=names[0],
                        operator=FilterOperator.EQ,
                    )
                ]
            )

        from llama_index.core.vector_stores import (
            FilterCondition,
            FilterOperator,
            MetadataFilter,
            MetadataFilters,
        )

        return MetadataFilters(
            filters=[
                MetadataFilter(key="file_name", value=name, operator=FilterOperator.EQ)
                for name in names
            ],
            condition=FilterCondition.OR,
        )

    @staticmethod
    def _extract_contexts(response: Any) -> List[str]:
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

    def _safe_count(self, chroma_collection: Any | None) -> int:
        if chroma_collection is None:
            return 0
        try:
            return int(chroma_collection.count())
        except Exception:  # noqa: BLE001
            return 0

    def purge_user(self, user_id: str) -> None:
        with self._lock:
            collection_name = settings.user_chroma_collection(user_id)
            try:
                from chromadb import PersistentClient

                client = PersistentClient(path=str(settings.chroma_path))
                try:
                    client.delete_collection(name=collection_name)
                    logger.info("Deleted Chroma collection '%s'.", collection_name)
                except Exception:  # noqa: BLE001
                    logger.debug("Chroma collection '%s' not found or already removed.", collection_name)
            except Exception:  # noqa: BLE001
                logger.exception("Failed to purge Chroma collection for user %s.", user_id)

            self._indexes.pop(user_id, None)
            self._chroma_collections.pop(user_id, None)
            self._initialized_users.discard(user_id)

    def delete_document(self, filename: str, user_id: str) -> None:
        with self._lock:
            _, chroma_collection = self._get_index(user_id)
            if chroma_collection is None:
                return
            try:
                records = chroma_collection.get(include=["metadatas"])
                ids_to_delete: List[str] = []
                for node_id, meta in zip(
                    records.get("ids") or [],
                    records.get("metadatas") or [],
                    strict=False,
                ):
                    if isinstance(meta, dict) and meta.get("file_name") == filename:
                        ids_to_delete.append(node_id)
                if ids_to_delete:
                    chroma_collection.delete(ids=ids_to_delete)
                    logger.info(
                        "Deleted %d chunks for '%s' (user=%s).",
                        len(ids_to_delete),
                        filename,
                        user_id,
                    )
            except Exception:  # noqa: BLE001
                logger.exception("Failed to delete document vectors from Chroma.")

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "globals_configured": self._globals_configured,
                "active_user_indexes": len(self._initialized_users),
                "llm_model": settings.llm_model,
                "embedding_model": settings.embedding_model,
                "chroma_path": str(settings.chroma_path),
            }


_engine: Optional[RAGEngine] = None
_engine_lock = threading.Lock()


def get_rag_engine() -> RAGEngine:
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = RAGEngine()
    return _engine
