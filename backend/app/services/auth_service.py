import re
from typing import Any

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, ConflictError, ValidationError
from app.core.security import (
    VALID_ROLES,
    assert_role,
    create_access_token,
    hash_password,
    resolve_signing_secret,
    verify_password,
)
from app.repositories.tenant_repo import TenantRepository


def _normalize_slug(slug: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", slug.strip().lower()).strip("-")
    if len(cleaned) < 2:
        raise ValidationError("tenant_slug must contain at least 2 alphanumeric characters.")
    return cleaned


class AuthService:
    """Business workflows for multi-tenant onboarding, authentication, and RBAC user management."""

    def __init__(self, tenant_repo: TenantRepository, settings: Settings) -> None:
        self._repo = tenant_repo
        self._settings = settings
        self._secret = resolve_signing_secret(settings.app_secret_key, settings.app_env)

    def _issue_token_response(self, tenant: Any, user: Any) -> dict[str, Any]:
        token = create_access_token(
            user_id=user.id,
            tenant_id=tenant.id,
            role=user.role,
            email=user.email,
            secret_key=self._secret,
            expires_minutes=self._settings.jwt_expiration_minutes,
        )
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": user.id,
                "tenant_id": user.tenant_id,
                "email": user.email,
                "role": user.role,
                "is_active": user.is_active,
            },
            "tenant": {
                "id": tenant.id,
                "name": tenant.name,
                "slug": tenant.slug,
                "retention_days": tenant.retention_days,
            },
        }

    async def register_tenant(
        self,
        *,
        tenant_name: str,
        tenant_slug: str,
        email: str,
        password: str,
        retention_days: int = 365,
    ) -> dict[str, Any]:
        slug = _normalize_slug(tenant_slug)
        if await self._repo.get_tenant_by_slug(slug) is not None:
            raise ConflictError(f"Tenant slug '{slug}' is already registered.")
        try:
            password_hash = hash_password(password)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        tenant, user = await self._repo.create_tenant_with_admin(
            tenant_name=tenant_name.strip(),
            tenant_slug=slug,
            retention_days=retention_days,
            email=email.strip().lower(),
            password_hash=password_hash,
        )
        await self._repo.write_audit_log(
            tenant_id=tenant.id,
            user_id=user.id,
            action="tenant.register",
            resource_type="tenant",
            resource_id=tenant.id,
            metadata={"slug": slug, "admin_email": user.email},
        )
        return self._issue_token_response(tenant, user)

    async def login(self, *, tenant_slug: str, email: str, password: str) -> dict[str, Any]:
        slug = _normalize_slug(tenant_slug)
        tenant = await self._repo.get_tenant_by_slug(slug)
        if tenant is None:
            raise AuthenticationError("Invalid tenant, email, or password.")

        user = await self._repo.get_user_by_email(tenant.id, email.strip().lower())
        if user is None or not user.is_active or not verify_password(password, user.password_hash):
            raise AuthenticationError("Invalid tenant, email, or password.")

        await self._repo.write_audit_log(
            tenant_id=tenant.id,
            user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=user.id,
        )
        return self._issue_token_response(tenant, user)

    async def get_profile(self, *, tenant_id: str, user_id: str) -> dict[str, Any]:
        tenant = await self._repo.get_tenant_by_id(tenant_id)
        user = await self._repo.get_user_by_id(tenant_id, user_id)
        if tenant is None or user is None:
            raise AuthenticationError("User session is no longer valid.")
        return {
            "user": {
                "id": user.id,
                "tenant_id": user.tenant_id,
                "email": user.email,
                "role": user.role,
                "is_active": user.is_active,
            },
            "tenant": {
                "id": tenant.id,
                "name": tenant.name,
                "slug": tenant.slug,
                "retention_days": tenant.retention_days,
            },
        }

    async def create_user(
        self,
        *,
        actor_role: str,
        actor_user_id: str,
        tenant_id: str,
        email: str,
        password: str,
        role: str,
    ) -> dict[str, Any]:
        assert_role(actor_role, ("admin",))
        if role not in VALID_ROLES:
            raise ValidationError(f"Invalid role '{role}'. Must be one of: admin, editor, viewer.")
        clean_email = email.strip().lower()
        if await self._repo.get_user_by_email(tenant_id, clean_email) is not None:
            raise ConflictError("A user with this email already exists in the tenant.")
        try:
            password_hash = hash_password(password)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        user = await self._repo.create_user(
            tenant_id=tenant_id,
            email=clean_email,
            password_hash=password_hash,
            role=role,
        )
        await self._repo.write_audit_log(
            tenant_id=tenant_id,
            user_id=actor_user_id,
            action="user.create",
            resource_type="user",
            resource_id=user.id,
            metadata={"email": user.email, "role": user.role},
        )
        return {
            "id": user.id,
            "tenant_id": user.tenant_id,
            "email": user.email,
            "role": user.role,
            "is_active": user.is_active,
        }

    async def list_users(self, *, actor_role: str, tenant_id: str) -> list[dict[str, Any]]:
        assert_role(actor_role, ("admin",))
        users = await self._repo.list_users(tenant_id)
        return [
            {
                "id": u.id,
                "tenant_id": u.tenant_id,
                "email": u.email,
                "role": u.role,
                "is_active": u.is_active,
                "created_at": u.created_at,
            }
            for u in users
        ]
