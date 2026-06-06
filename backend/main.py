import backend.instrumentation  # noqa: F401  (MUST be first: wires tracing before LlamaIndex loads)

"""FastAPI application exposing the RAG pipeline as a decoupled REST service.

Endpoints
---------
GET  /            -> service banner
GET  /health      -> liveness + index status (used by the Streamlit sidebar)
GET  /documents   -> list every document indexed into Chroma (all sessions)
POST /upload      -> multipart file upload; saves + indexes a document
POST /query       -> JSON body { "question": "..." }; returns a structured answer

CORS is wide-open by design so the separately-hosted Streamlit frontend (and the
evaluation harness) can call the API without proxy gymnastics.
"""

import logging
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.config import settings
from backend.rag_engine import get_engine

logger = logging.getLogger("llmops.api")
logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Eagerly initialize the engine on startup so the first request is fast."""
    try:
        get_engine().initialize()
        logger.info("RAG engine initialized at startup.")
    except Exception as exc:  # noqa: BLE001
        # Don't kill the server: surface the error on first real request instead.
        logger.warning("Deferred engine init (startup): %s", exc)
    yield


app = FastAPI(
    title="LLMOps RAG Pipeline API",
    description=(
        "Decoupled FastAPI backend orchestrating LlamaIndex + ChromaDB + Gemini, "
        "instrumented end-to-end with Arize Phoenix."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# --- CORS: allow the decoupled Streamlit frontend to talk to us freely. ------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Pydantic request / response schemas (strict typing at the API boundary)
# ---------------------------------------------------------------------------
class QueryRequest(BaseModel):
    """JSON body for the /query endpoint."""

    question: str = Field(..., min_length=1, description="The user's question.")
    top_k: int = Field(
        default=settings.top_k_retrieval,
        ge=1,
        le=50,
        description="Retriever top-k.",
    )


class QueryResponse(BaseModel):
    """Structured response returned by /query."""

    answer: str
    contexts: List[str]
    source_count: int


class UploadResponse(BaseModel):
    """Structured response returned by /upload."""

    status: str
    filename: str
    chunks_added: int
    total_chunks: int


class HealthResponse(BaseModel):
    """Structured response returned by /health."""

    status: str
    backend_url: str
    phoenix_ui_url: str
    index: Dict[str, Any]


class DocumentInfo(BaseModel):
    """A single indexed source document and its chunk count."""

    file_name: str
    chunks: int


class DocumentsResponse(BaseModel):
    """Structured response returned by /documents."""

    count: int
    total_chunks: int
    documents: List[DocumentInfo]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/")
def root() -> Dict[str, str]:
    """Simple banner so hitting the root URL is informative."""
    return {
        "service": "LLMOps RAG Pipeline API",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness probe + index status for the frontend sidebar."""
    try:
        index_status = get_engine().status()
    except Exception as exc:  # noqa: BLE001
        index_status = {"initialized": False, "error": str(exc)}
    return HealthResponse(
        status="ok",
        backend_url=settings.backend_url,
        phoenix_ui_url=settings.phoenix_ui_url,
        index=index_status,
    )


@app.get("/documents", response_model=DocumentsResponse)
def documents() -> DocumentsResponse:
    """List every document indexed into Chroma across all sessions.

    Reads persisted node metadata directly from ChromaDB, so the result survives
    process restarts (unlike the in-memory ``ingested_files`` in ``/health``).
    """
    try:
        docs = get_engine().list_documents()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to list indexed documents.")
        raise HTTPException(
            status_code=500, detail=f"Could not list documents: {exc}"
        ) from exc

    return DocumentsResponse(
        count=len(docs),
        total_chunks=sum(int(d.get("chunks", 0)) for d in docs),
        documents=[DocumentInfo(**d) for d in docs],
    )


@app.post("/upload", response_model=UploadResponse)
async def upload(file: UploadFile = File(...)) -> UploadResponse:
    """Save an uploaded document to disk and index it into ChromaDB."""
    if file.filename is None:
        raise HTTPException(status_code=400, detail="Uploaded file has no filename.")

    settings.ensure_directories()
    dest: Path = settings.upload_path / Path(file.filename).name

    # 1) Persist the raw upload to local disk.
    try:
        with dest.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to save uploaded file.")
        raise HTTPException(
            status_code=500, detail=f"Could not save uploaded file: {exc}"
        ) from exc
    finally:
        await file.close()

    if dest.stat().st_size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    # 2) Index the document (parse -> chunk -> embed -> persist).
    try:
        result = get_engine().ingest_file(str(dest))
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to index uploaded file.")
        raise HTTPException(
            status_code=500, detail=f"Indexing failed: {exc}"
        ) from exc

    return UploadResponse(
        status="indexed",
        filename=result["filename"],
        chunks_added=result["chunks_added"],
        total_chunks=result["total_chunks"],
    )


@app.post("/query", response_model=QueryResponse)
def query(payload: QueryRequest) -> QueryResponse:
    """Answer a question using retrieval-augmented generation over the index."""
    try:
        result = get_engine().query(payload.question, top_k=payload.top_k)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("Query execution failed.")
        raise HTTPException(
            status_code=500, detail=f"Query failed: {exc}"
        ) from exc

    return QueryResponse(
        answer=result["answer"],
        contexts=result["contexts"],
        source_count=result["source_count"],
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=settings.backend_host,
        port=settings.backend_port,
        reload=False,
    )
