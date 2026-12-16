from datetime import datetime

from pydantic import BaseModel, Field


class TextDocumentRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    source_type: str = Field(default="text", max_length=50)


class DocumentSubmissionResponse(BaseModel):
    document_id: str
    job_id: str
    status: str
    deduplicated: bool
    message: str


class DocumentSummaryResponse(BaseModel):
    id: str
    title: str
    source_type: str
    status: str
    chunk_count: int
    created_at: datetime
    expires_at: datetime | None = None


class DocumentChunkResponse(BaseModel):
    chunk_index: int
    chunk_text: str
    token_count: int


class DocumentDetailResponse(DocumentSummaryResponse):
    chunks: list[DocumentChunkResponse]


class IngestionJobResponse(BaseModel):
    id: str
    document_id: str
    status: str
    attempts: int
    entities_extracted: int
    relationships_created: int
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class DeleteDocumentResponse(BaseModel):
    deleted: bool
    document_id: str


class RetentionPurgeResponse(BaseModel):
    purged_count: int
