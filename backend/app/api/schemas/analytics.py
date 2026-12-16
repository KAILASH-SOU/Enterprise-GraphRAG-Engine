from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AnalyticsSummaryResponse(BaseModel):
    total_documents: int
    total_chunks: int
    total_queries: int
    cache_hits: int
    cache_hit_rate: float
    total_tokens: int
    total_cost_usd: float
    estimated_savings_usd: float
    p50_latency_ms: float
    p95_latency_ms: float


class QueryLogResponse(BaseModel):
    id: str
    query_text: str
    query_type: str
    retrieval_mode: str
    model_used: str
    cache_hit: bool
    total_tokens: int
    estimated_cost_usd: float
    latency_ms: float
    created_at: datetime


class AuditLogResponse(BaseModel):
    id: str
    tenant_id: str
    user_id: str | None = None
    action: str
    resource_type: str
    resource_id: str
    metadata: dict[str, Any]
    created_at: datetime
