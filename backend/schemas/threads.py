from uuid import UUID

from pydantic import BaseModel, Field

from backend.config import settings


class ThreadCreate(BaseModel):
    title: str = Field(default="New chat", max_length=200)


class ThreadUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class ThreadResponse(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str


class MessageResponse(BaseModel):
    id: str
    role: str
    content: str
    contexts: list[str] | None = None
    created_at: str


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1)
    top_k: int = Field(default=settings.top_k_retrieval, ge=1, le=50)
    use_history: bool = True
    document_ids: list[UUID] | None = Field(default=None, max_length=50)


class MessageCreateResponse(BaseModel):
    user_message: MessageResponse
    assistant_message: MessageResponse
    answer: str
    contexts: list[str]
    source_count: int
    query_trace: dict | None = None
    validation: dict | None = None
