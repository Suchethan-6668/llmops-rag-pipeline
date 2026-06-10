from __future__ import annotations

import logging
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.db.models import Document, User
from backend.db.session import get_db
from backend.rag_engine import get_rag_engine
from backend.supabase_admin import delete_supabase_auth_user
from backend.users import get_current_user

logger = logging.getLogger("llmops.account")
router = APIRouter(prefix="/account", tags=["account"])


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    if not settings.auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account deletion is only available when authentication is enabled.",
        )

    if not current_user.supabase_user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account is not linked to Supabase auth.",
        )

    user_id_str = str(current_user.id)
    supabase_user_id = current_user.supabase_user_id

    result = await db.execute(select(Document).where(Document.user_id == current_user.id))
    document_paths = [Path(doc.storage_path) for doc in result.scalars().all()]
    upload_dir = settings.upload_path / user_id_str

    await db.delete(current_user)
    delete_supabase_auth_user(supabase_user_id)

    for path in document_paths:
        if path.exists():
            path.unlink(missing_ok=True)

    if upload_dir.exists():
        shutil.rmtree(upload_dir, ignore_errors=True)

    try:
        get_rag_engine().purge_user(user_id_str)
    except Exception:  # noqa: BLE001
        logger.exception("Failed to purge vector index for user %s", user_id_str)

    logger.info("Deleted account for user %s (supabase=%s)", user_id_str, supabase_user_id)
