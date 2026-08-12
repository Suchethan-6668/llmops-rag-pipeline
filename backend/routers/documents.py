from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.db.models import Document, User
from backend.db.session import get_db
from backend.instrumentation import (
    annotate_openinference_span,
    attach_current_otel_context,
    get_tracer,
)
from backend.rate_limit import limiter
from backend.rag_engine import get_rag_engine
from backend.schemas.documents import (
    DocumentMetadataResponse,
    DocumentResponse,
    DocumentsListResponse,
)
from backend.users import get_current_user

logger = logging.getLogger("llmops.documents")
router = APIRouter(prefix="/documents", tags=["documents"])


def _doc_response(doc: Document) -> DocumentResponse:
    meta_raw = doc.document_metadata or {}
    metadata = None
    if meta_raw:
        metadata = DocumentMetadataResponse(
            document_title=meta_raw.get("document_title"),
            summary=meta_raw.get("summary"),
            keywords=list(meta_raw.get("keywords") or []),
            file_type=meta_raw.get("file_type"),
            page_count=meta_raw.get("page_count"),
            word_count=meta_raw.get("word_count"),
        )
    return DocumentResponse(
        id=str(doc.id),
        filename=doc.filename,
        chunk_count=doc.chunk_count,
        created_at=doc.created_at.isoformat(),
        metadata=metadata,
    )


def _validate_upload(file: UploadFile) -> str:
    if file.filename is None:
        raise HTTPException(status_code=400, detail="Uploaded file has no filename.")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in settings.allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Allowed: {sorted(settings.allowed_extensions)}",
        )
    return Path(file.filename).name


@router.get("", response_model=DocumentsListResponse)
async def list_documents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentsListResponse:
    result = await db.execute(
        select(Document)
        .where(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
    )
    docs = result.scalars().all()
    total_chunks = sum(d.chunk_count for d in docs)
    return DocumentsListResponse(
        count=len(docs),
        total_chunks=total_chunks,
        documents=[_doc_response(d) for d in docs],
    )


@router.post("/upload")
@limiter.limit("5/minute")
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    force: bool = Form(False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    filename = _validate_upload(file)
    user_id_str = str(current_user.id)
    dest_dir = settings.user_upload_path(user_id_str)
    dest: Path = dest_dir / filename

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

    size = dest.stat().st_size
    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if size > settings.max_upload_bytes:
        dest.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail=f"File exceeds maximum size of {settings.max_upload_bytes} bytes.",
        )

    collection = settings.user_chroma_collection(user_id_str)
    logger.info("Indexing '%s' for user %s…", filename, user_id_str)
    tracer = get_tracer()
    try:
        with tracer.start_as_current_span("llmops.ingest") as span:
            span.set_attribute("user_id", user_id_str)
            span.set_attribute("document.filename", filename)
            span.set_attribute("document.force", bool(force))
            annotate_openinference_span(
                span, kind="CHAIN", input_value=filename
            )
            result = await asyncio.to_thread(
                attach_current_otel_context(
                    lambda: get_rag_engine().ingest_file(
                        str(dest),
                        user_id_str,
                        force=force,
                    )
                )
            )
            span.set_attribute("document.status", str(result.get("status") or ""))
            span.set_attribute(
                "document.chunks_added", int(result.get("chunks_added") or 0)
            )
            chunks = int(result.get("chunks_added") or 0)
            annotate_openinference_span(
                span,
                kind="CHAIN",
                output_value=(
                    f"status={result.get('status') or ''} chunks_added={chunks}"
                ),
                status_ok=True,
            )
    except Exception as exc:  # noqa: BLE001
        dest.unlink(missing_ok=True)
        logger.exception("Failed to index uploaded file.")
        raise HTTPException(status_code=500, detail=f"Indexing failed: {exc}") from exc

    status = result.get("status", "indexed")

    if status == "duplicate" and not result.get("indexed", True):
        dest.unlink(missing_ok=True)
        return {
            "status": "duplicate",
            "filename": result["filename"],
            "chunks_added": 0,
            "duplicate_of": list(result.get("duplicate_of") or []),
        }

    existing = await db.execute(
        select(Document).where(
            Document.user_id == current_user.id,
            Document.filename == filename,
        )
    )
    doc = existing.scalar_one_or_none()

    if status == "unchanged" and doc is not None:
        return {
            "status": "unchanged",
            "id": str(doc.id),
            "filename": result["filename"],
            "chunks_added": 0,
        }

    chunk_count = result["chunks_added"]
    doc_metadata = result.get("document_metadata")
    if doc is None:
        doc = Document(
            user_id=current_user.id,
            filename=filename,
            storage_path=str(dest),
            chroma_collection=collection,
            chunk_count=chunk_count,
            document_metadata=doc_metadata,
        )
        db.add(doc)
    else:
        doc.chunk_count = chunk_count
        doc.storage_path = str(dest)
        if doc_metadata:
            doc.document_metadata = doc_metadata

    await db.flush()

    return {
        "status": status,
        "id": str(doc.id),
        "filename": result["filename"],
        "chunks_added": chunk_count,
        "duplicate_of": list(result.get("duplicate_of") or []),
    }


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.user_id == current_user.id,
        )
    )
    doc = result.scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    user_id_str = str(current_user.id)
    try:
        get_rag_engine().delete_document(doc.filename, user_id=user_id_str)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not remove vectors for %s: %s", doc.filename, exc)

    path = Path(doc.storage_path)
    if path.exists():
        path.unlink(missing_ok=True)

    await db.delete(doc)
