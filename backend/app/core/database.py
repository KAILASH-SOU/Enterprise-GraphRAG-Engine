from app.core.config import Settings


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