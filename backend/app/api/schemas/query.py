from typing import Literal

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    retrieval_mode: Literal["auto", "hybrid", "vector", "graph", "global"] = "auto"
    top_k: int = Field(default=5, ge=1, le=20)
    use_cache: bool = True
    document_ids: list[str] | None = None


class CitationItem(BaseModel):
    document_id: str
    document_title: str = ""
    chunk_index: int
    snippet: str
    score: float
    source: str


class GraphPathItem(BaseModel):
    source: str
    relation: str
    target: str
    description: str = ""


class QueryUsageMetrics(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    cache_hit: bool
    model_used: str
    latency_ms: float


class QueryResponse(BaseModel):
    answer: str
    query_type: str
    retrieval_mode_used: str
    citations: list[CitationItem]
    graph_paths: list[GraphPathItem]
    communities_used: list[str]
    usage: QueryUsageMetrics
