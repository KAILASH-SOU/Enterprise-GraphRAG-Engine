import json
import uuid
from typing import Any

from app.models.domain import TenantRecord, UserRecord


class TenantRepository:
    """PostgreSQL repository for tenants, users, and audit logs."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def get_tenant_by_slug(self, slug: str) -> TenantRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT id, name, slug, retention_days, created_at FROM tenants WHERE slug = $1",
                slug,
            )
        if row is None:
            return None
        return TenantRecord(**dict(row))

    async def get_tenant_by_id(self, tenant_id: str) -> TenantRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT id, name, slug, retention_days, created_at FROM tenants WHERE id = $1",
                tenant_id,
            )
        if row is None:
            return None
        return TenantRecord(**dict(row))

    async def create_tenant_with_admin(
        self,
        *,
        tenant_name: str,
        tenant_slug: str,
        retention_days: int,
        email: str,
        password_hash: str,
    ) -> tuple[TenantRecord, UserRecord]:
        tenant_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                tenant_row = await conn.fetchrow(
                    """
                    INSERT INTO tenants (id, name, slug, retention_days)
                    VALUES ($1, $2, $3, $4)
                    RETURNING id, name, slug, retention_days, created_at
                    """,
                    tenant_id,
                    tenant_name,
                    tenant_slug,
                    retention_days,
                )
                user_row = await conn.fetchrow(
                    """
                    INSERT INTO users (id, tenant_id, email, password_hash, role, is_active)
                    VALUES ($1, $2, $3, $4, 'admin', TRUE)
                    RETURNING id, tenant_id, email, password_hash, role, is_active, created_at
                    """,
                    user_id,
                    tenant_id,
                    email.lower(),
                    password_hash,
                )
        return TenantRecord(**dict(tenant_row)), UserRecord(**dict(user_row))

    async def get_user_by_email(self, tenant_id: str, email: str) -> UserRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, tenant_id, email, password_hash, role, is_active, created_at
                FROM users
                WHERE tenant_id = $1 AND email = $2
                """,
                tenant_id,
                email.lower(),
            )
        if row is None:
            return None
        return UserRecord(**dict(row))

    async def get_user_by_id(self, tenant_id: str, user_id: str) -> UserRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, tenant_id, email, password_hash, role, is_active, created_at
                FROM users
                WHERE tenant_id = $1 AND id = $2
                """,
                tenant_id,
                user_id,
            )
        if row is None:
            return None
        return UserRecord(**dict(row))

    async def create_user(
        self,
        *,
        tenant_id: str,
        email: str,
        password_hash: str,
        role: str,
    ) -> UserRecord:
        user_id = str(uuid.uuid4())
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO users (id, tenant_id, email, password_hash, role, is_active)
                VALUES ($1, $2, $3, $4, $5, TRUE)
                RETURNING id, tenant_id, email, password_hash, role, is_active, created_at
                """,
                user_id,
                tenant_id,
                email.lower(),
                password_hash,
                role,
            )
        return UserRecord(**dict(row))

    async def list_users(self, tenant_id: str) -> list[UserRecord]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, tenant_id, email, password_hash, role, is_active, created_at
                FROM users
                WHERE tenant_id = $1
                ORDER BY created_at ASC
                """,
                tenant_id,
            )
        return [UserRecord(**dict(row)) for row in rows]

    async def write_audit_log(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        action: str,
        resource_type: str,
        resource_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        log_id = str(uuid.uuid4())
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO audit_logs (
                    id, tenant_id, user_id, action, resource_type, resource_id, metadata_json
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                log_id,
                tenant_id,
                user_id,
                action,
                resource_type,
                resource_id,
                json.dumps(metadata or {}),
            )

    async def list_audit_logs(self, tenant_id: str, limit: int = 50) -> list[dict[str, Any]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, tenant_id, user_id, action, resource_type, resource_id,
                       metadata_json, created_at
                FROM audit_logs
                WHERE tenant_id = $1
                ORDER BY created_at DESC
                LIMIT $2
                """,
                tenant_id,
                limit,
            )
        results = []
        for row in rows:
            item = dict(row)
            item["metadata"] = json.loads(item.pop("metadata_json", "{}") or "{}")
            results.append(item)
        return results
