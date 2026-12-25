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
    embedding_provider: str = "openai"
    app_debug: bool = False
    app_secret_key: str = ""
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    qdrant_collection_name: str = "graphrag_embeddings"
    vector_backend: str = "qdrant"
    pinecone_api_key: str = ""
    pinecone_index_name: str = "graphrag-embeddings"
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    pinecone_host: str = ""
    postgres_url: str = "postgresql://localhost:5432"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "graphrag"
    postgres_sslmode: str = ""
    app_env: str = "development"
    allowed_origins: tuple[str, ...] = ("http://localhost:8501", "http://127.0.0.1:8501")
    log_level: str = "INFO"
    rate_limit_per_minute: int = 120
    max_upload_bytes: int = 10 * 1024 * 1024
    openai_base_url: str = ""
    openai_complex_model: str = "gpt-4o-mini"
    embedding_dimension: int = 1536
    max_context_tokens: int = 3500
    llm_timeout_seconds: float = 30.0
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    celery_task_always_eager: bool = False
    cache_ttl_seconds: int = 3600
    jwt_expiration_minutes: int = 1440


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in ("true", "1", "yes", "on")


def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Required environment variable '{name}' is not set or is empty.")
    return value


def load_settings() -> Settings:
    neo4j_uri = _require_env("NEO4J_URI")
    neo4j_username = _require_env("NEO4J_USERNAME")
    neo4j_password = _require_env("NEO4J_PASSWORD")
    neo4j_database = os.environ.get("NEO4J_DATABASE", "neo4j").strip()

    groq_api_key = os.environ.get("GROQ_API_KEY", "").strip()
    openai_api_key = os.environ.get("OPENAI_API_KEY", "").strip() or groq_api_key
    if not openai_api_key:
        raise ValueError(
            "Required environment variable 'OPENAI_API_KEY' (or 'GROQ_API_KEY') "
            "is not set or is empty."
        )

    raw_base_url = os.environ.get("OPENAI_BASE_URL", "").strip()
    is_groq = bool(groq_api_key and not os.environ.get("OPENAI_API_KEY", "").strip()) or (
        "groq.com" in raw_base_url.lower()
    )
    openai_base_url = raw_base_url or ("https://api.groq.com/openai/v1" if is_groq else "")

    default_model = "llama-3.1-8b-instant" if is_groq else "gpt-4o-mini"
    default_complex_model = "llama-3.3-70b-versatile" if is_groq else default_model
    openai_model = os.environ.get("OPENAI_MODEL", "").strip() or default_model
    openai_complex_model = (
        os.environ.get("OPENAI_COMPLEX_MODEL", "").strip()
        or (default_complex_model if is_groq else openai_model)
    )

    app_env = os.environ.get("APP_ENV", "development").strip().lower()
    app_debug = _parse_bool(os.environ.get("APP_DEBUG"), default=False)
    app_secret_key = os.environ.get("APP_SECRET_KEY", "").strip()

    if app_env == "production":
        if app_debug:
            raise ValueError("APP_DEBUG must be false when APP_ENV=production.")
        if len(app_secret_key) < 32:
            raise ValueError(
                "APP_SECRET_KEY must be at least 32 characters when APP_ENV=production."
            )

    origins_raw = os.environ.get(
        "ALLOWED_ORIGINS", "http://localhost:8501,http://127.0.0.1:8501"
    ).strip()
    allowed_origins = tuple(o.strip() for o in origins_raw.split(",") if o.strip())

    qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333").strip()
    qdrant_api_key = os.environ.get("QDRANT_API_KEY", "").strip()
    qdrant_collection_name = os.environ.get("QDRANT_COLLECTION_NAME", "graphrag_embeddings").strip()

    pinecone_api_key = os.environ.get("PINECONE_API_KEY", "").strip()
    pinecone_index_name = os.environ.get("PINECONE_INDEX_NAME", "graphrag-embeddings").strip()
    pinecone_cloud = os.environ.get("PINECONE_CLOUD", "aws").strip().lower()
    pinecone_region = os.environ.get("PINECONE_REGION", "us-east-1").strip().lower()
    pinecone_host = os.environ.get("PINECONE_HOST", "").strip()

    raw_vector_backend = os.environ.get("VECTOR_BACKEND", "").strip().lower()
    vector_backend = raw_vector_backend or ("pinecone" if pinecone_api_key else "qdrant")
    if vector_backend not in ("qdrant", "pinecone"):
        raise ValueError(
            f"Unsupported VECTOR_BACKEND '{vector_backend}'. Expected 'qdrant' or 'pinecone'."
        )
    if vector_backend == "pinecone" and not pinecone_api_key:
        raise ValueError("PINECONE_API_KEY is required when VECTOR_BACKEND=pinecone.")

    raw_embedding_provider = os.environ.get("EMBEDDING_PROVIDER", "").strip().lower()
    embedding_provider = raw_embedding_provider or (
        "pinecone" if (is_groq and pinecone_api_key) else "openai"
    )
    if embedding_provider not in ("openai", "pinecone"):
        raise ValueError(
            f"Unsupported EMBEDDING_PROVIDER '{embedding_provider}'. "
            "Expected 'openai' or 'pinecone'."
        )
    if embedding_provider == "pinecone" and not pinecone_api_key:
        raise ValueError("PINECONE_API_KEY is required when EMBEDDING_PROVIDER=pinecone.")

    default_emb_model = (
        "llama-text-embed-v2" if embedding_provider == "pinecone" else "text-embedding-3-small"
    )
    default_emb_dim = 1024 if embedding_provider == "pinecone" else 1536
    openai_embedding_model = (
        os.environ.get("OPENAI_EMBEDDING_MODEL", "").strip() or default_emb_model
    )
    raw_emb_dim = os.environ.get("EMBEDDING_DIMENSION", "").strip()
    embedding_dimension = int(raw_emb_dim) if raw_emb_dim else default_emb_dim

    postgres_url = os.environ.get("POSTGRES_URL", "postgresql://localhost:5432").strip()
    postgres_user = os.environ.get("POSTGRES_USER", "postgres").strip()
    postgres_password = os.environ.get("POSTGRES_PASSWORD", "postgres").strip()
    postgres_db = os.environ.get("POSTGRES_DB", "graphrag").strip()
    postgres_sslmode = os.environ.get("POSTGRES_SSLMODE", "").strip().lower()

    redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0").strip()
    celery_broker_url = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/1").strip()
    celery_result_backend = os.environ.get(
        "CELERY_RESULT_BACKEND", "redis://localhost:6379/2"
    ).strip()

    return Settings(
        neo4j_uri=neo4j_uri,
        neo4j_username=neo4j_username,
        neo4j_password=neo4j_password,
        neo4j_database=neo4j_database,
        openai_api_key=openai_api_key,
        openai_base_url=openai_base_url,
        openai_model=openai_model,
        openai_complex_model=openai_complex_model,
        openai_embedding_model=openai_embedding_model,
        embedding_provider=embedding_provider,
        app_debug=app_debug,
        app_secret_key=app_secret_key,
        app_env=app_env,
        allowed_origins=allowed_origins,
        log_level=os.environ.get("LOG_LEVEL", "INFO").strip().upper(),
        rate_limit_per_minute=int(os.environ.get("RATE_LIMIT_PER_MINUTE", "120")),
        max_upload_bytes=int(os.environ.get("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))),
        embedding_dimension=embedding_dimension,
        max_context_tokens=int(os.environ.get("MAX_CONTEXT_TOKENS", "3500")),
        llm_timeout_seconds=float(os.environ.get("LLM_TIMEOUT_SECONDS", "30.0")),
        qdrant_url=qdrant_url,
        qdrant_api_key=qdrant_api_key,
        qdrant_collection_name=qdrant_collection_name,
        vector_backend=vector_backend,
        pinecone_api_key=pinecone_api_key,
        pinecone_index_name=pinecone_index_name,
        pinecone_cloud=pinecone_cloud,
        pinecone_region=pinecone_region,
        pinecone_host=pinecone_host,
        postgres_url=postgres_url,
        postgres_user=postgres_user,
        postgres_password=postgres_password,
        postgres_db=postgres_db,
        postgres_sslmode=postgres_sslmode,
        redis_url=redis_url,
        celery_broker_url=celery_broker_url,
        celery_result_backend=celery_result_backend,
        celery_task_always_eager=_parse_bool(
            os.environ.get("CELERY_TASK_ALWAYS_EAGER"), default=False
        ),
        cache_ttl_seconds=int(os.environ.get("CACHE_TTL_SECONDS", "3600")),
        jwt_expiration_minutes=int(os.environ.get("JWT_EXPIRATION_MINUTES", "1440")),
    )
