from datetime import datetime

from pydantic import BaseModel


class EntitySummaryResponse(BaseModel):
    canonical_name: str
    name: str
    entity_type: str
    description: str = ""
    community_id: str = ""
    degree: int = 0


class SubgraphNode(BaseModel):
    name: str
    entity_type: str


class SubgraphEdge(BaseModel):
    source: str
    source_type: str | None = None
    relation: str
    target: str
    target_type: str | None = None


class SubgraphResponse(BaseModel):
    nodes: list[SubgraphNode]
    edges: list[SubgraphEdge]


class CommunitySummaryResponse(BaseModel):
    community_key: str
    title: str
    summary: str
    entity_count: int
    updated_at: datetime | None = None


class RebuildCommunitiesResponse(BaseModel):
    community_count: int
    communities: list[CommunitySummaryResponse]
