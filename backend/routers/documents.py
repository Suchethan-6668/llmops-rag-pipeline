from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.db.models import Document, User
from backend.db.session import get_db
from backend.rate_limit import limiter
from backend.rag_engine import get_rag_engine
from backend.schemas.documents import DocumentResponse, DocumentsListResponse
from backend.users import get_current_user

logger = logging.getLogger("llmops.documents")
router = APIRouter(prefix="/documents", tags=["documents"])


def _doc_response(doc: Document) -> DocumentResponse:
    return DocumentResponse(
        id=str(doc.id),
        filename=doc.filename,
        chunk_count=doc.chunk_count,
        created_at=doc.created_at.isoformat(),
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
    try:
        result = await asyncio.to_thread(
            get_rag_engine().ingest_file, str(dest), user_id_str
        )
    except Exception as exc:  # noqa: BLE001
        dest.unlink(missing_ok=True)
        logger.exception("Failed to index uploaded file.")
        raise HTTPException(status_code=500, detail=f"Indexing failed: {exc}") from exc

    doc = Document(
        user_id=current_user.id,
        filename=filename,
        storage_path=str(dest),
        chroma_collection=collection,
        chunk_count=result["chunks_added"],
    )
    db.add(doc)
    await db.flush()

    return {
        "status": "indexed",
        "id": str(doc.id),
        "filename": result["filename"],
        "chunks_added": result["chunks_added"],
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
