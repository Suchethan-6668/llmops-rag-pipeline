from __future__ import annotations

import logging
import uuid

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth_jwt import verify_supabase_access_token
from backend.config import settings
from backend.db.models import User
from backend.db.session import get_db, get_session_factory

logger = logging.getLogger("llmops.users")

_UNUSED_PASSWORD_HASH = "$2b$12$llmops.local.user.no.login.required.placeholder.hash"


async def _get_or_create_default_user(db: AsyncSession) -> User:
    result = await db.execute(
        select(User).where(User.email == settings.default_user_email)
    )
    user = result.scalar_one_or_none()
    if user is not None:
        return user
    any_user = await db.execute(select(User).order_by(User.created_at.asc()).limit(1))
    existing = any_user.scalar_one_or_none()
    if existing is not None:
        logger.debug("Using existing user %s as default", existing.id)
        return existing
    user = User(
        email=settings.default_user_email,
        hashed_password=_UNUSED_PASSWORD_HASH,
        display_name=settings.default_user_display_name,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    logger.debug("Created default user %s", user.id)
    return user


async def _get_or_create_supabase_user(
    db: AsyncSession,
    *,
    supabase_user_id: str,
    email: str,
    display_name: str | None,
) -> User:
    result = await db.execute(
        select(User).where(User.supabase_user_id == supabase_user_id)
    )
    user = result.scalar_one_or_none()
    if user is not None:
        if email and user.email != email:
            user.email = email
        if display_name and user.display_name != display_name:
            user.display_name = display_name
        return user

    by_email = await db.execute(select(User).where(User.email == email))
    user = by_email.scalar_one_or_none()
    if user is not None:
        user.supabase_user_id = supabase_user_id
        if display_name and not user.display_name:
            user.display_name = display_name
        logger.debug("Linked Supabase user %s to row %s", supabase_user_id, user.id)
        return user

    user = User(
        email=email,
        supabase_user_id=supabase_user_id,
        hashed_password=_UNUSED_PASSWORD_HASH,
        display_name=display_name or email.split("@")[0],
        is_active=True,
    )
    db.add(user)
    await db.flush()
    logger.debug("Created user for Supabase id=%s", supabase_user_id)
    return user


async def ensure_default_user() -> None:
    if settings.auth_enabled:
        return
    factory = get_session_factory()
    async with factory() as session:
        try:
            await _get_or_create_default_user(session)
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_current_user(
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> User:
    if not settings.auth_enabled:
        return await _get_or_create_default_user(db)

    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated. Sign in and retry.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = authorization.split(" ", 1)[1].strip()
    payload = verify_supabase_access_token(token)

    sub = payload.get("sub")
    if not sub or not isinstance(sub, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: missing user id.",
        )
    try:
        uuid.UUID(sub)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: malformed user id.",
        ) from exc

    email = payload.get("email")
    if not email or not isinstance(email, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: missing email.",
        )

    metadata = payload.get("user_metadata") or {}
    display_name = None
    if isinstance(metadata, dict):
        raw_name = metadata.get("display_name") or metadata.get("full_name")
        if isinstance(raw_name, str) and raw_name.strip():
            display_name = raw_name.strip()

    return await _get_or_create_supabase_user(
        db,
        supabase_user_id=sub,
        email=email,
        display_name=display_name,
    )

