from typing import Any

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

MIGRATIONS: list[tuple[str, str]] = [
    (
        "001_initial_schema",
        """
        CREATE TABLE IF NOT EXISTS tenants (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            retention_days INTEGER NOT NULL DEFAULT 365,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'editor', 'viewer')),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (tenant_id, email)
        );

        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            uploaded_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            title TEXT NOT NULL,
            source_type TEXT NOT NULL DEFAULT 'text',
            content_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            chunk_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            expires_at TIMESTAMPTZ,
            UNIQUE (tenant_id, content_hash)
        );

        CREATE INDEX IF NOT EXISTS idx_documents_tenant_created
            ON documents (tenant_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS document_chunks (
            id BIGSERIAL PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            chunk_index INTEGER NOT NULL,
            chunk_text TEXT NOT NULL,
            chunk_hash TEXT NOT NULL DEFAULT '',
            token_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (document_id, chunk_index)
        );

        CREATE INDEX IF NOT EXISTS idx_chunks_tenant_doc
            ON document_chunks (tenant_id, document_id);

        CREATE TABLE IF NOT EXISTS ingestion_jobs (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            celery_task_id TEXT,
            status TEXT NOT NULL DEFAULT 'queued',
            attempts INTEGER NOT NULL DEFAULT 0,
            entities_extracted INTEGER NOT NULL DEFAULT 0,
            relationships_created INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            completed_at TIMESTAMPTZ
        );

        CREATE INDEX IF NOT EXISTS idx_jobs_tenant_status
            ON ingestion_jobs (tenant_id, status, created_at DESC);

        CREATE TABLE IF NOT EXISTS graph_communities (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            community_key TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            entity_count INTEGER NOT NULL DEFAULT 0,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (tenant_id, community_key)
        );

        CREATE TABLE IF NOT EXISTS query_logs (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
            query_text TEXT NOT NULL,
            query_type TEXT NOT NULL,
            retrieval_mode TEXT NOT NULL,
            model_used TEXT NOT NULL,
            cache_hit BOOLEAN NOT NULL DEFAULT FALSE,
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            estimated_cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
            latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE INDEX IF NOT EXISTS idx_query_logs_tenant_created
            ON query_logs (tenant_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS audit_logs (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            resource_type TEXT NOT NULL,
            resource_id TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE INDEX IF NOT EXISTS idx_audit_logs_tenant_created
            ON audit_logs (tenant_id, created_at DESC);
        """,
    ),
]


async def run_postgres_migrations(postgres_pool: Any) -> None:
    """Applies idempotent PostgreSQL DDL migrations inside a transaction."""
    async with postgres_pool.acquire() as conn:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        for version, sql in MIGRATIONS:
            already_applied = await conn.fetchval(
                "SELECT 1 FROM schema_migrations WHERE version = $1",
                version,
            )
            if already_applied:
                continue
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES ($1)",
                    version,
                )
            logger.info("Applied PostgreSQL migration", extra={"extra_data": {"version": version}})


def ensure_qdrant_collection(qdrant_client: Any, settings: Settings) -> None:
    """Ensures the Qdrant vector collection and tenant payload indexes exist."""
    from qdrant_client.models import Distance, PayloadSchemaType, VectorParams

    existing = {c.name for c in qdrant_client.get_collections().collections}
    if settings.qdrant_collection_name not in existing:
        qdrant_client.create_collection(
            collection_name=settings.qdrant_collection_name,
            vectors_config=VectorParams(
                size=settings.embedding_dimension,
                distance=Distance.COSINE,
            ),
        )
        logger.info(
            "Created Qdrant collection",
            extra={"extra_data": {"collection": settings.qdrant_collection_name}},
        )

    for field_name in ("tenant_id", "document_id"):
        qdrant_client.create_payload_index(
            collection_name=settings.qdrant_collection_name,
            field_name=field_name,
            field_schema=PayloadSchemaType.KEYWORD,
        )


def ensure_pinecone_index(pinecone_client: Any, settings: Settings) -> None:
    """Ensures the configured Pinecone serverless index exists."""
    index_name = settings.pinecone_index_name
    if settings.pinecone_host:
        return

    exists = False
    if hasattr(pinecone_client, "has_index"):
        exists = bool(pinecone_client.has_index(index_name))
    else:
        listed = pinecone_client.list_indexes()
        if hasattr(listed, "names"):
            exists = index_name in set(listed.names())
        else:
            existing_names: set[str] = set()
            for item in listed:
                name = item.get("name") if isinstance(item, dict) else getattr(item, "name", "")
                if name:
                    existing_names.add(str(name))
            exists = index_name in existing_names

    if not exists:
        from pinecone import ServerlessSpec

        pinecone_client.create_index(
            name=index_name,
            dimension=settings.embedding_dimension,
            metric="cosine",
            spec=ServerlessSpec(
                cloud=settings.pinecone_cloud,
                region=settings.pinecone_region,
            ),
        )
        logger.info(
            "Created Pinecone index",
            extra={
                "extra_data": {
                    "index_name": index_name,
                    "dimension": settings.embedding_dimension,
                    "cloud": settings.pinecone_cloud,
                    "region": settings.pinecone_region,
                }
            },
        )


def ensure_vector_store(vector_client: Any, settings: Settings) -> None:
    """Initializes the configured vector backend (Pinecone index or Qdrant collection)."""
    if settings.vector_backend == "pinecone":
        ensure_pinecone_index(vector_client, settings)
    else:
        ensure_qdrant_collection(vector_client, settings)


def ensure_neo4j_indexes(neo4j_driver: Any, settings: Settings) -> None:
    """Creates Neo4j indexes for fast tenant-scoped graph lookups."""
    statements = [
        "CREATE INDEX doc_tenant_id_idx IF NOT EXISTS FOR (d:Document) ON (d.tenant_id, d.id)",
        "CREATE INDEX chunk_tenant_id_idx IF NOT EXISTS FOR (c:Chunk) ON (c.tenant_id, c.id)",
        (
            "CREATE INDEX entity_tenant_canonical_idx IF NOT EXISTS "
            "FOR (e:Entity) ON (e.tenant_id, e.canonical_name)"
        ),
        (
            "CREATE INDEX community_tenant_id_idx IF NOT EXISTS "
            "FOR (c:Community) ON (c.tenant_id, c.community_id)"
        ),
    ]
    with neo4j_driver.session(database=settings.neo4j_database) as session:
        for stmt in statements:
            session.run(stmt)
