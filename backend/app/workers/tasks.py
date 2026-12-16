import asyncio
from typing import Any

from app.core.config import load_settings
from app.core.database import (
    get_neo4j_driver,
    get_postgres_pool,
    get_qdrant_client,
    get_redis_client,
)
from app.core.llm import get_openai_client
from app.core.logging import get_logger
from app.pipeline.ingest import run_enterprise_ingestion
from app.repositories.cache_repo import CacheRepository
from app.repositories.document_repo import DocumentRepository
from app.repositories.graph_repo import GraphRepository
from app.repositories.vector_repo import VectorRepository
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


async def _execute_ingestion_async(payload: dict[str, Any]) -> dict[str, Any]:
    settings = load_settings()
    postgres_pool = await get_postgres_pool(settings)
    neo4j_driver = get_neo4j_driver(settings)
    qdrant_client = get_qdrant_client(settings)
    redis_client = get_redis_client(settings)
    openai_client = get_openai_client(settings)

    try:
        doc_repo = DocumentRepository(postgres_pool)
        vector_repo = VectorRepository(qdrant_client, settings.qdrant_collection_name)
        graph_repo = GraphRepository(neo4j_driver, settings.neo4j_database)
        cache_repo = CacheRepository(redis_client, settings.cache_ttl_seconds)

        return await run_enterprise_ingestion(
            tenant_id=payload["tenant_id"],
            document_id=payload["document_id"],
            job_id=payload["job_id"],
            title=payload["title"],
            source_type=payload["source_type"],
            text=payload["text"],
            settings=settings,
            document_repo=doc_repo,
            vector_repo=vector_repo,
            graph_repo=graph_repo,
            cache_repo=cache_repo,
            openai_client=openai_client,
        )
    finally:
        await redis_client.aclose()
        await postgres_pool.close()
        neo4j_driver.close()


@celery_app.task(
    name="enterprise_graphrag.ingest_document",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def ingest_document_task(self: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Celery task executing idempotent GraphRAG document ingestion with retry backoff."""
    logger.info(
        "Starting background ingestion task",
        extra={
            "extra_data": {
                "task_id": getattr(self.request, "id", ""),
                "document_id": payload.get("document_id"),
                "tenant_id": payload.get("tenant_id"),
            }
        },
    )
    return asyncio.run(_execute_ingestion_async(payload))


def dispatch_ingestion_task(payload: dict[str, Any]) -> str:
    """Enqueues a document ingestion task onto Celery and returns its task ID."""
    async_result = ingest_document_task.delay(payload)
    return str(async_result.id)
