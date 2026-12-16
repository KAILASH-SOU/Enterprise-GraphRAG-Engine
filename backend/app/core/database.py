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