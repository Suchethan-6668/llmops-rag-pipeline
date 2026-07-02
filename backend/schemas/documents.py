from pydantic import BaseModel, Field


class DocumentMetadataResponse(BaseModel):
    document_title: str | None = None
    summary: str | None = None
    keywords: list[str] = Field(default_factory=list)
    file_type: str | None = None
    page_count: int | None = None
    word_count: int | None = None


class DocumentResponse(BaseModel):
    id: str
    filename: str
    chunk_count: int
    created_at: str
    metadata: DocumentMetadataResponse | None = None


class DocumentsListResponse(BaseModel):
    count: int
    total_chunks: int
    documents: list[DocumentResponse]
