from typing import Any

from app.core.security import assert_role
from app.repositories.analytics_repo import AnalyticsRepository
from app.repositories.tenant_repo import TenantRepository


class AnalyticsService:
    """Provides tenant cost, latency, usage analytics, and admin audit log access."""

    def __init__(
        self,
        *,
        analytics_repo: AnalyticsRepository,
        tenant_repo: TenantRepository,
    ) -> None:
        self._analytics_repo = analytics_repo
        self._tenant_repo = tenant_repo

    async def get_summary(self, *, tenant_id: str) -> dict[str, Any]:
        return await self._analytics_repo.get_summary(tenant_id)

    async def list_recent_queries(self, *, tenant_id: str, limit: int = 25) -> list[dict[str, Any]]:
        return await self._analytics_repo.list_recent_queries(tenant_id, limit=limit)

    async def list_audit_logs(
        self, *, tenant_id: str, user_role: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        assert_role(user_role, ("admin",))
        return await self._tenant_repo.list_audit_logs(tenant_id, limit=limit)
