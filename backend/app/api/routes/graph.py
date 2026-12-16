from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_current_user, get_graph_service
from app.api.schemas.graph import (
    CommunitySummaryResponse,
    EntitySummaryResponse,
    RebuildCommunitiesResponse,
    SubgraphResponse,
)
from app.core.security import TokenPayload
from app.services.graph_service import GraphService

router = APIRouter(prefix="/api/v1/graph", tags=["graph"])


@router.get("/entities", response_model=list[EntitySummaryResponse])
async def list_entities(
    search: str = Query(default=""),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: TokenPayload = Depends(get_current_user),
    graph_service: GraphService = Depends(get_graph_service),
) -> list[EntitySummaryResponse]:
    rows = graph_service.list_entities(
        tenant_id=current_user.tenant_id,
        search=search,
        limit=limit,
    )
    return [EntitySummaryResponse(**row) for row in rows]


@router.get("/subgraph", response_model=SubgraphResponse)
async def get_subgraph(
    entity: str = Query(default=""),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: TokenPayload = Depends(get_current_user),
    graph_service: GraphService = Depends(get_graph_service),
) -> SubgraphResponse:
    data = graph_service.get_subgraph(
        tenant_id=current_user.tenant_id,
        entity=entity,
        limit=limit,
    )
    return SubgraphResponse(**data)


@router.get("/communities", response_model=list[CommunitySummaryResponse])
async def list_communities(
    current_user: TokenPayload = Depends(get_current_user),
    graph_service: GraphService = Depends(get_graph_service),
) -> list[CommunitySummaryResponse]:
    rows = await graph_service.list_communities(tenant_id=current_user.tenant_id)
    return [CommunitySummaryResponse(**row) for row in rows]


@router.post("/communities/rebuild", response_model=RebuildCommunitiesResponse)
async def rebuild_communities(
    current_user: TokenPayload = Depends(get_current_user),
    graph_service: GraphService = Depends(get_graph_service),
) -> RebuildCommunitiesResponse:
    result = await graph_service.rebuild_communities(
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        user_role=current_user.role,
    )
    return RebuildCommunitiesResponse(**result)
