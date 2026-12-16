from app.core.config import Settings
from urllib.parse import urlparse


def get_neo4j_driver(settings: Settings) -> "neo4j.Driver":
    try:
        from neo4j import GraphDatabase
    except ImportError:
        raise ImportError(
            "The 'neo4j' package is not installed. "
            "Install it with: uv add neo4j"
        )

    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
    )

    return driver


def get_qdrant_client(settings: Settings) -> "QdrantClient":
    try:
        from qdrant_client import QdrantClient
    except ImportError:
        raise ImportError(
            "The 'qdrant-client' package is not installed. "
            "Install it with: uv add qdrant-client"
        )

    client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key or None,
    )

    return client


async def get_postgres_pool(settings: Settings):
    try:
        import asyncpg
    except ImportError:
        raise ImportError(
            "The 'asyncpg' package is not installed. "
            "Install it with: uv add asyncpg"
        )

    parsed = urlparse(settings.postgres_url)

    pool = await asyncpg.create_pool(
        host=parsed.hostname or "localhost",
        port=parsed.port or 5432,
        user=settings.postgres_user,
        password=settings.postgres_password or None,
        database=settings.postgres_db,
    )

    return pool