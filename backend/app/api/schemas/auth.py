from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class RegisterTenantRequest(BaseModel):
    tenant_name: str = Field(min_length=2, max_length=120)
    tenant_slug: str = Field(min_length=2, max_length=64)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    retention_days: int = Field(default=365, ge=1, le=3650)


class LoginRequest(BaseModel):
    tenant_slug: str = Field(min_length=2, max_length=64)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class CreateUserRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["admin", "editor", "viewer"] = "viewer"


class UserResponse(BaseModel):
    id: str
    tenant_id: str
    email: str
    role: str
    is_active: bool
    created_at: datetime | None = None


class TenantResponse(BaseModel):
    id: str
    name: str
    slug: str
    retention_days: int


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
    tenant: TenantResponse


class ProfileResponse(BaseModel):
    user: UserResponse
    tenant: TenantResponse
