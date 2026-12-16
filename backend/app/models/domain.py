from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TenantRecord:
    id: str
    name: str
    slug: str
    retention_days: int
    created_at: datetime


@dataclass(frozen=True)
class UserRecord:
    id: str
    tenant_id: str
    email: str
    password_hash: str
    role: str
    is_active: bool
    created_at: datetime


@dataclass(frozen=True)
class DocumentRecord:
    id: str
    tenant_id: str
    uploaded_by: str | None
    title: str
    source_type: str
    content_hash: str
    status: str
    chunk_count: int
    created_at: datetime
    expires_at: datetime | None


@dataclass(frozen=True)
class IngestionJobRecord:
    id: str
    tenant_id: str
    document_id: str
    celery_task_id: str | None
    status: str
    attempts: int
    entities_extracted: int
    relationships_created: int
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


@dataclass(frozen=True)
class ExtractedEntity:
    name: str
    canonical_name: str
    entity_type: str
    description: str = ""


@dataclass(frozen=True)
class ExtractedRelationship:
    source: str
    target: str
    relation_type: str
    description: str = ""
