from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.db.models import Document, Message, Thread, User
from backend.db.session import get_db
from backend.instrumentation import (
    annotate_openinference_span,
    attach_current_otel_context,
    get_tracer,
)
from backend.rate_limit import limiter
from backend.rag_engine import get_rag_engine
from backend.schemas.threads import (
    MessageCreate,
    MessageCreateResponse,
    MessageResponse,
    ThreadCreate,
    ThreadResponse,
    ThreadUpdate,
)
from backend.users import get_current_user

logger = logging.getLogger("llmops.threads")
router = APIRouter(prefix="/threads", tags=["threads"])


def _thread_response(thread: Thread) -> ThreadResponse:
    return ThreadResponse(
        id=str(thread.id),
        title=thread.title,
        created_at=thread.created_at.isoformat(),
        updated_at=thread.updated_at.isoformat(),
    )


def _message_response(msg: Message) -> MessageResponse:
    contexts = msg.contexts if isinstance(msg.contexts, list) else None
    return MessageResponse(
        id=str(msg.id),
        role=msg.role,
        content=msg.content,
        contexts=contexts,
        created_at=msg.created_at.isoformat(),
    )


async def _get_owned_thread(
    thread_id: UUID,
    user: User,
    db: AsyncSession,
) -> Thread:
    result = await db.execute(
        select(Thread).where(Thread.id == thread_id, Thread.user_id == user.id)
    )
    thread = result.scalar_one_or_none()
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    return thread


@router.get("", response_model=list[ThreadResponse])
async def list_threads(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ThreadResponse]:
    result = await db.execute(
        select(Thread)
        .where(Thread.user_id == current_user.id)
        .order_by(Thread.updated_at.desc())
    )
    threads = result.scalars().all()
    return [_thread_response(t) for t in threads]


@router.post("", response_model=ThreadResponse, status_code=status.HTTP_201_CREATED)
async def create_thread(
    payload: ThreadCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ThreadResponse:
    thread = Thread(user_id=current_user.id, title=payload.title)
    db.add(thread)
    await db.flush()
    return _thread_response(thread)


@router.patch("/{thread_id}", response_model=ThreadResponse)
async def update_thread(
    thread_id: UUID,
    payload: ThreadUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ThreadResponse:
    thread = await _get_owned_thread(thread_id, current_user, db)
    thread.title = payload.title
    await db.flush()
    return _thread_response(thread)


@router.delete("/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_thread(
    thread_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    thread = await _get_owned_thread(thread_id, current_user, db)
    await db.delete(thread)


@router.get("/{thread_id}/messages", response_model=list[MessageResponse])
async def list_messages(
    thread_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MessageResponse]:
    await _get_owned_thread(thread_id, current_user, db)
    result = await db.execute(
        select(Message)
        .where(Message.thread_id == thread_id)
        .order_by(Message.created_at.asc())
    )
    messages = result.scalars().all()
    return [_message_response(m) for m in messages]


def _build_history_prompt(history: list[Message], question: str) -> str:
    if not history:
        return question

    lines: list[str] = ["Previous conversation:"]
    for msg in history:
        speaker = "User" if msg.role == "user" else "Assistant"
        lines.append(f"{speaker}: {msg.content}")
    lines.append(f"\nUser: {question}")
    lines.append(
        "\nAnswer the user's latest question. Use prior conversation for context "
        "when relevant, and ground factual claims in the retrieved documents."
    )
    return "\n".join(lines)


@router.post("/{thread_id}/messages", response_model=MessageCreateResponse)
@limiter.limit("30/minute")
async def send_message(
    request: Request,
    thread_id: UUID,
    payload: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageCreateResponse:
    thread = await _get_owned_thread(thread_id, current_user, db)

    history: list[Message] = []
    if payload.use_history:
        hist_result = await db.execute(
            select(Message)
            .where(Message.thread_id == thread_id)
            .order_by(Message.created_at.desc())
            .limit(settings.chat_history_limit)
        )
        history = list(reversed(hist_result.scalars().all()))

    question = payload.content.strip()
    rag_question = _build_history_prompt(history, question) if history else question

    document_filenames: list[str] | None = None
    if payload.document_ids:
        doc_result = await db.execute(
            select(Document).where(
                Document.user_id == current_user.id,
                Document.id.in_(payload.document_ids),
            )
        )
        docs = doc_result.scalars().all()
        found_ids = {doc.id for doc in docs}
        missing = [doc_id for doc_id in payload.document_ids if doc_id not in found_ids]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="One or more selected documents were not found.",
            )
        document_filenames = [doc.filename for doc in docs]

    user_id_str = str(current_user.id)
    tracer = get_tracer()
    try:
        with tracer.start_as_current_span("llmops.chat") as span:
            span.set_attribute("user_id", user_id_str)
            span.set_attribute("thread_id", str(thread_id))
            span.set_attribute("rag.top_k", int(payload.top_k or settings.top_k_retrieval))
            span.set_attribute("rag.use_history", bool(payload.use_history))
            if document_filenames:
                span.set_attribute("rag.document_count", len(document_filenames))
            annotate_openinference_span(
                span, kind="CHAIN", input_value=rag_question or question
            )

            result = await asyncio.to_thread(
                attach_current_otel_context(
                    lambda: get_rag_engine().query(
                        rag_question,
                        payload.top_k,
                        user_id_str,
                        document_filenames,
                    )
                )
            )
            intent = ((result.get("query_trace") or {}).get("intent")) or ""
            if intent:
                span.set_attribute("rag.intent", str(intent))
            span.set_attribute("rag.source_count", int(result.get("source_count") or 0))
            annotate_openinference_span(
                span,
                kind="CHAIN",
                output_value=str(result.get("answer") or ""),
                status_ok=True,
            )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("RAG query failed for thread %s", thread_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Query failed: {exc}",
        ) from exc

    user_msg = Message(
        thread_id=thread_id,
        user_id=current_user.id,
        role="user",
        content=question,
    )
    assistant_msg = Message(
        thread_id=thread_id,
        user_id=None,
        role="assistant",
        content=result["answer"],
        contexts=result["contexts"],
    )
    db.add(user_msg)
    db.add(assistant_msg)
    thread.updated_at = datetime.now(timezone.utc)
    await db.flush()
    return MessageCreateResponse(
        user_message=_message_response(user_msg),
        assistant_message=_message_response(assistant_msg),
        answer=result["answer"],
        contexts=result["contexts"],
        source_count=result["source_count"],
        query_trace=result.get("query_trace"),
        validation=result.get("validation"),
    )
