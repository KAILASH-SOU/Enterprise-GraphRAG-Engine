from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_analytics_service, get_current_user
from app.api.schemas.analytics import (
    AnalyticsSummaryResponse,
    AuditLogResponse,
    QueryLogResponse,
)
from app.core.security import TokenPayload
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummaryResponse)
async def get_analytics_summary(
    current_user: TokenPayload = Depends(get_current_user),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
) -> AnalyticsSummaryResponse:
    summary = await analytics_service.get_summary(tenant_id=current_user.tenant_id)
    return AnalyticsSummaryResponse(**summary)


@router.get("/queries", response_model=list[QueryLogResponse])
async def list_recent_queries(
    limit: int = Query(default=25, ge=1, le=200),
    current_user: TokenPayload = Depends(get_current_user),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
) -> list[QueryLogResponse]:
    rows = await analytics_service.list_recent_queries(
        tenant_id=current_user.tenant_id, limit=limit
    )
    return [QueryLogResponse(**row) for row in rows]


@router.get("/audit-logs", response_model=list[AuditLogResponse])
async def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: TokenPayload = Depends(get_current_user),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
) -> list[AuditLogResponse]:
    rows = await analytics_service.list_audit_logs(
        tenant_id=current_user.tenant_id,
        user_role=current_user.role,
        limit=limit,
    )
    return [AuditLogResponse(**row) for row in rows]
