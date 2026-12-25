from fastapi import Depends, Header, Request

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, RateLimitError
from app.core.security import TokenPayload, decode_access_token, resolve_signing_secret
from app.repositories.analytics_repo import AnalyticsRepository
from app.repositories.cache_repo import CacheRepository
from app.repositories.document_repo import DocumentRepository
from app.repositories.graph_repo import GraphRepository
from app.repositories.tenant_repo import TenantRepository
from app.repositories.vector_repo import (
    PineconeVectorRepository,
    VectorRepository,
    create_vector_repository,
)
from app.services.analytics_service import AnalyticsService
from app.services.auth_service import AuthService
from app.services.document_service import DocumentService
from app.services.graph_service import GraphService
from app.services.retrieval_service import RetrievalService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_tenant_repo(request: Request) -> TenantRepository:
    return TenantRepository(request.app.state.postgres_pool)


def get_document_repo(request: Request) -> DocumentRepository:
    return DocumentRepository(request.app.state.postgres_pool)


def get_analytics_repo(request: Request) -> AnalyticsRepository:
    return AnalyticsRepository(request.app.state.postgres_pool)


def get_vector_repo(
    request: Request, settings: Settings = Depends(get_settings)
) -> VectorRepository | PineconeVectorRepository:
    vector_client = getattr(request.app.state, "vector_client", None)
    if vector_client is None:
        vector_client = getattr(request.app.state, "qdrant_client", None)
    return create_vector_repository(vector_client, settings)


def get_graph_repo(request: Request, settings: Settings = Depends(get_settings)) -> GraphRepository:
    return GraphRepository(request.app.state.neo4j_driver, settings.neo4j_database)


def get_cache_repo(request: Request, settings: Settings = Depends(get_settings)) -> CacheRepository:
    redis_client = getattr(request.app.state, "redis_client", None)
    return CacheRepository(redis_client, settings.cache_ttl_seconds)


def get_auth_service(
    tenant_repo: TenantRepository = Depends(get_tenant_repo),
    settings: Settings = Depends(get_settings),
) -> AuthService:
    return AuthService(tenant_repo, settings)


def get_document_service(
    request: Request,
    settings: Settings = Depends(get_settings),
    document_repo: DocumentRepository = Depends(get_document_repo),
    tenant_repo: TenantRepository = Depends(get_tenant_repo),
    vector_repo: VectorRepository | PineconeVectorRepository = Depends(get_vector_repo),
    graph_repo: GraphRepository = Depends(get_graph_repo),
    cache_repo: CacheRepository = Depends(get_cache_repo),
) -> DocumentService:
    dispatcher = getattr(request.app.state, "task_dispatcher", None)
    return DocumentService(
        settings=settings,
        document_repo=document_repo,
        tenant_repo=tenant_repo,
        vector_repo=vector_repo,
        graph_repo=graph_repo,
        cache_repo=cache_repo,
        openai_client=request.app.state.openai_client,
        task_dispatcher=dispatcher,
    )


def get_retrieval_service(
    request: Request,
    settings: Settings = Depends(get_settings),
    document_repo: DocumentRepository = Depends(get_document_repo),
    vector_repo: VectorRepository | PineconeVectorRepository = Depends(get_vector_repo),
    graph_repo: GraphRepository = Depends(get_graph_repo),
    cache_repo: CacheRepository = Depends(get_cache_repo),
    analytics_repo: AnalyticsRepository = Depends(get_analytics_repo),
    tenant_repo: TenantRepository = Depends(get_tenant_repo),
) -> RetrievalService:
    return RetrievalService(
        settings=settings,
        document_repo=document_repo,
        vector_repo=vector_repo,
        graph_repo=graph_repo,
        cache_repo=cache_repo,
        analytics_repo=analytics_repo,
        tenant_repo=tenant_repo,
        openai_client=request.app.state.openai_client,
    )


def get_graph_service(
    request: Request,
    settings: Settings = Depends(get_settings),
    graph_repo: GraphRepository = Depends(get_graph_repo),
    document_repo: DocumentRepository = Depends(get_document_repo),
    tenant_repo: TenantRepository = Depends(get_tenant_repo),
    cache_repo: CacheRepository = Depends(get_cache_repo),
) -> GraphService:
    return GraphService(
        settings=settings,
        graph_repo=graph_repo,
        document_repo=document_repo,
        tenant_repo=tenant_repo,
        cache_repo=cache_repo,
        openai_client=request.app.state.openai_client,
    )


def get_analytics_service(
    analytics_repo: AnalyticsRepository = Depends(get_analytics_repo),
    tenant_repo: TenantRepository = Depends(get_tenant_repo),
) -> AnalyticsService:
    return AnalyticsService(analytics_repo=analytics_repo, tenant_repo=tenant_repo)


async def get_current_user(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    cache_repo: CacheRepository = Depends(get_cache_repo),
) -> TokenPayload:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthenticationError("Missing Bearer authentication token.")
    token = authorization.split(" ", 1)[1].strip()
    secret = resolve_signing_secret(settings.app_secret_key, settings.app_env)
    payload = decode_access_token(token, secret)

    allowed = await cache_repo.check_rate_limit(payload.tenant_id, settings.rate_limit_per_minute)
    if not allowed:
        raise RateLimitError()
    return payload
