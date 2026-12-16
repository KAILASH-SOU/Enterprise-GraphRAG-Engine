from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_auth_service, get_current_user
from app.api.schemas.auth import (
    AuthTokenResponse,
    CreateUserRequest,
    LoginRequest,
    ProfileResponse,
    RegisterTenantRequest,
    UserResponse,
)
from app.core.security import TokenPayload
from app.services.auth_service import AuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
async def register_tenant(
    body: RegisterTenantRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthTokenResponse:
    result = await auth_service.register_tenant(
        tenant_name=body.tenant_name,
        tenant_slug=body.tenant_slug,
        email=body.email,
        password=body.password,
        retention_days=body.retention_days,
    )
    return AuthTokenResponse(**result)


@router.post("/login", response_model=AuthTokenResponse)
async def login(
    body: LoginRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthTokenResponse:
    result = await auth_service.login(
        tenant_slug=body.tenant_slug,
        email=body.email,
        password=body.password,
    )
    return AuthTokenResponse(**result)


@router.get("/me", response_model=ProfileResponse)
async def get_me(
    current_user: TokenPayload = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> ProfileResponse:
    result = await auth_service.get_profile(
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
    )
    return ProfileResponse(**result)


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: CreateUserRequest,
    current_user: TokenPayload = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    result = await auth_service.create_user(
        actor_role=current_user.role,
        actor_user_id=current_user.user_id,
        tenant_id=current_user.tenant_id,
        email=body.email,
        password=body.password,
        role=body.role,
    )
    return UserResponse(**result)


@router.get("/users", response_model=list[UserResponse])
async def list_users(
    current_user: TokenPayload = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> list[UserResponse]:
    rows = await auth_service.list_users(
        actor_role=current_user.role,
        tenant_id=current_user.tenant_id,
    )
    return [UserResponse(**row) for row in rows]
