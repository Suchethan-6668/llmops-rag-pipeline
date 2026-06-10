from pydantic import BaseModel


class DocumentResponse(BaseModel):
    id: str
    filename: str
    chunk_count: int
    created_at: str


class DocumentsListResponse(BaseModel):
    count: int
    total_chunks: int
    documents: list[DocumentResponse]
