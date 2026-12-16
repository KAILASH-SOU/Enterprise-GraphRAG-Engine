import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    neo4j_uri: str
    neo4j_username: str
    neo4j_password: str
    openai_api_key: str
    neo4j_database: str = "neo4j"
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    app_debug: bool = False
    app_secret_key: str = ""
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    qdrant_collection_name: str = "graphrag_embeddings"
    postgres_url: str = "postgresql://localhost:5432"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "graphrag"


def load_settings() -> Settings:
    neo4j_uri = os.environ.get("NEO4J_URI", "").strip()
    if not neo4j_uri:
        raise ValueError("Required environment variable 'NEO4J_URI' is not set or is empty.")

    neo4j_username = os.environ.get("NEO4J_USERNAME", "").strip()
    if not neo4j_username:
        raise ValueError("Required environment variable 'NEO4J_USERNAME' is not set or is empty.")

    neo4j_password = os.environ.get("NEO4J_PASSWORD", "").strip()
    if not neo4j_password:
        raise ValueError("Required environment variable 'NEO4J_PASSWORD' is not set or is empty.")

    neo4j_database = os.environ.get("NEO4J_DATABASE", "neo4j").strip()

    openai_api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not openai_api_key:
        raise ValueError("Required environment variable 'OPENAI_API_KEY' is not set or is empty.")

    openai_model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()

    openai_embedding_model = os.environ.get("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small").strip()

    app_debug_raw = os.environ.get("APP_DEBUG", "false").strip().lower()
    app_debug = app_debug_raw in ("true", "1", "yes", "on")

    app_secret_key = os.environ.get("APP_SECRET_KEY", "").strip()

    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333").strip()
    qdrant_api_key = os.environ.get("QDRANT_API_KEY", "").strip()
    qdrant_collection_name = os.environ.get("QDRANT_COLLECTION_NAME", "graphrag_embeddings").strip()

    postgres_url = os.environ.get("POSTGRES_URL", "postgresql://localhost:5432").strip()
    postgres_user = os.environ.get("POSTGRES_USER", "postgres").strip()
    postgres_password = os.environ.get("POSTGRES_PASSWORD", "postgres").strip()
    postgres_db = os.environ.get("POSTGRES_DB", "graphrag").strip()

    return Settings(
        neo4j_uri=neo4j_uri,
        neo4j_username=neo4j_username,
        neo4j_password=neo4j_password,
        neo4j_database=neo4j_database,
        openai_api_key=openai_api_key,
        openai_model=openai_model,
        openai_embedding_model=openai_embedding_model,
        app_debug=app_debug,
        app_secret_key=app_secret_key,
        qdrant_url=qdrant_url,
        qdrant_api_key=qdrant_api_key,
        qdrant_collection_name=qdrant_collection_name,
        postgres_url=postgres_url,
        postgres_user=postgres_user,
        postgres_password=postgres_password,
        postgres_db=postgres_db,
    )
