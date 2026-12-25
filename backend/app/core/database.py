from typing import Any
from urllib.parse import parse_qs, urlparse

from app.core.config import Settings

try:
    from qdrant_client import QdrantClient
except ImportError:  # pragma: no cover
    QdrantClient = None  # type: ignore[assignment,misc]

Pinecone: Any
try:
    from pinecone import Pinecone as _Pinecone

    Pinecone = _Pinecone
except ImportError:  # pragma: no cover
    Pinecone = None


def get_neo4j_driver(settings: Settings) -> Any:
    """Creates a Neo4j driver configured from application settings."""
    try:
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise ImportError(
            "The 'neo4j' package is not installed. Install it with: uv add neo4j"
        ) from exc

    return GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
    )


def get_qdrant_client(settings: Settings) -> Any:
    """Creates a Qdrant vector database client from application settings."""
    if QdrantClient is None:
        raise ImportError(
            "The 'qdrant-client' package is not installed. Install it with: uv add qdrant-client"
        )

    url = settings.qdrant_url.strip()
    if url == ":memory:":
        return QdrantClient(":memory:")
    if url.startswith("local://"):
        return QdrantClient(path=url.removeprefix("local://"))

    return QdrantClient(
        url=url,
        api_key=settings.qdrant_api_key or None,
    )


def get_pinecone_client(settings: Settings) -> Any:
    """Creates a Pinecone vector database client from application settings."""
    if Pinecone is None:
        raise ImportError(
            "The 'pinecone' package is not installed. Install it with: uv add pinecone"
        )
    api_key = settings.pinecone_api_key.strip()
    if not api_key:
        raise ValueError("PINECONE_API_KEY is required to initialize the Pinecone client.")

    return Pinecone(api_key=api_key)


def get_vector_client(settings: Settings) -> Any:
    """Creates the configured vector store client (Pinecone or Qdrant)."""
    if settings.vector_backend == "pinecone":
        return get_pinecone_client(settings)
    return get_qdrant_client(settings)


async def get_postgres_pool(settings: Settings) -> Any:
    """Creates an asyncpg connection pool for PostgreSQL."""
    try:
        import asyncpg
    except ImportError as exc:
        raise ImportError(
            "The 'asyncpg' package is not installed. Install it with: uv add asyncpg"
        ) from exc

    parsed = urlparse(settings.postgres_url)
    query_sslmode = parse_qs(parsed.query).get("sslmode", [""])[0].strip().lower()
    sslmode = settings.postgres_sslmode.strip().lower() or query_sslmode

    pool_kwargs: dict[str, Any] = {
        "host": parsed.hostname or "localhost",
        "port": parsed.port or 5432,
        "user": settings.postgres_user,
        "password": settings.postgres_password or None,
        "database": settings.postgres_db,
    }
    if sslmode:
        allowed_sslmodes = ("disable", "allow", "prefer", "require", "verify-ca", "verify-full")
        if sslmode not in allowed_sslmodes:
            raise ValueError(
                f"Unsupported POSTGRES_SSLMODE '{sslmode}'. "
                f"Expected one of: {', '.join(allowed_sslmodes)}."
            )
        pool_kwargs["ssl"] = sslmode

    return await asyncpg.create_pool(**pool_kwargs)


def get_redis_client(settings: Settings) -> Any:
    """Creates an async Redis client for caching and rate limiting."""
    try:
        import redis.asyncio as redis_async
    except ImportError as exc:
        raise ImportError(
            "The 'redis' package is not installed. Install it with: uv add redis"
        ) from exc

    return redis_async.from_url(settings.redis_url, decode_responses=True)
