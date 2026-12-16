import uuid
from datetime import datetime
from typing import Any

from app.models.domain import DocumentRecord, IngestionJobRecord


class DocumentRepository:
    """PostgreSQL repository for tenant-scoped documents, chunks, and ingestion jobs."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def get_by_content_hash(
        self, tenant_id: str, content_hash: str
    ) -> DocumentRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, tenant_id, uploaded_by, title, source_type, content_hash,
                       status, chunk_count, created_at, expires_at
                FROM documents
                WHERE tenant_id = $1 AND content_hash = $2
                """,
                tenant_id,
                content_hash,
            )
        return DocumentRecord(**dict(row)) if row else None

    async def get_document(self, tenant_id: str, document_id: str) -> DocumentRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, tenant_id, uploaded_by, title, source_type, content_hash,
                       status, chunk_count, created_at, expires_at
                FROM documents
                WHERE tenant_id = $1 AND id = $2
                """,
                tenant_id,
                document_id,
            )
        return DocumentRecord(**dict(row)) if row else None

    async def list_documents(self, tenant_id: str, limit: int = 50) -> list[DocumentRecord]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, tenant_id, uploaded_by, title, source_type, content_hash,
                       status, chunk_count, created_at, expires_at
                FROM documents
                WHERE tenant_id = $1
                ORDER BY created_at DESC
                LIMIT $2
                """,
                tenant_id,
                limit,
            )
        return [DocumentRecord(**dict(row)) for row in rows]

    async def create_document_and_job(
        self,
        *,
        tenant_id: str,
        uploaded_by: str | None,
        title: str,
        source_type: str,
        content_hash: str,
        expires_at: datetime | None,
    ) -> tuple[DocumentRecord, IngestionJobRecord]:
        document_id = str(uuid.uuid4())
        job_id = str(uuid.uuid4())
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                doc_row = await conn.fetchrow(
                    """
                    INSERT INTO documents (
                        id, tenant_id, uploaded_by, title, source_type, content_hash,
                        status, chunk_count, expires_at
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, 'pending', 0, $7)
                    RETURNING id, tenant_id, uploaded_by, title, source_type, content_hash,
                              status, chunk_count, created_at, expires_at
                    """,
                    document_id,
                    tenant_id,
                    uploaded_by,
                    title,
                    source_type,
                    content_hash,
                    expires_at,
                )
                job_row = await conn.fetchrow(
                    """
                    INSERT INTO ingestion_jobs (id, tenant_id, document_id, status)
                    VALUES ($1, $2, $3, 'queued')
                    RETURNING id, tenant_id, document_id, celery_task_id, status, attempts,
                              entities_extracted, relationships_created, error_message,
                              created_at, completed_at
                    """,
                    job_id,
                    tenant_id,
                    document_id,
                )
        return DocumentRecord(**dict(doc_row)), IngestionJobRecord(**dict(job_row))

    async def set_job_celery_id(
        self, tenant_id: str, job_id: str, celery_task_id: str
    ) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE ingestion_jobs
                SET celery_task_id = $1
                WHERE tenant_id = $2 AND id = $3
                """,
                celery_task_id,
                tenant_id,
                job_id,
            )

    async def mark_job_processing(self, tenant_id: str, job_id: str, document_id: str) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    UPDATE ingestion_jobs
                    SET status = 'processing', attempts = attempts + 1, error_message = NULL
                    WHERE tenant_id = $1 AND id = $2
                    """,
                    tenant_id,
                    job_id,
                )
                await conn.execute(
                    """
                    UPDATE documents
                    SET status = 'processing'
                    WHERE tenant_id = $1 AND id = $2
                    """,
                    tenant_id,
                    document_id,
                )

    async def replace_chunks_and_complete_job(
        self,
        *,
        tenant_id: str,
        document_id: str,
        job_id: str,
        chunks: list[tuple[int, str, str, int]],
        entities_extracted: int,
        relationships_created: int,
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "DELETE FROM document_chunks WHERE tenant_id = $1 AND document_id = $2",
                    tenant_id,
                    document_id,
                )
                if chunks:
                    await conn.executemany(
                        """
                        INSERT INTO document_chunks (
                            tenant_id, document_id, chunk_index, chunk_text, chunk_hash, token_count
                        )
                        VALUES ($1, $2, $3, $4, $5, $6)
                        """,
                        [
                            (tenant_id, document_id, idx, text, chunk_hash, token_count)
                            for idx, text, chunk_hash, token_count in chunks
                        ],
                    )
                await conn.execute(
                    """
                    UPDATE documents
                    SET status = 'completed', chunk_count = $1
                    WHERE tenant_id = $2 AND id = $3
                    """,
                    len(chunks),
                    tenant_id,
                    document_id,
                )
                await conn.execute(
                    """
                    UPDATE ingestion_jobs
                    SET status = 'completed',
                        entities_extracted = $1,
                        relationships_created = $2,
                        completed_at = NOW()
                    WHERE tenant_id = $3 AND id = $4
                    """,
                    entities_extracted,
                    relationships_created,
                    tenant_id,
                    job_id,
                )

    async def mark_job_failed(
        self, tenant_id: str, job_id: str, document_id: str, error_message: str
    ) -> None:
        safe_error = error_message[:500]
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    UPDATE ingestion_jobs
                    SET status = 'failed', error_message = $1, completed_at = NOW()
                    WHERE tenant_id = $2 AND id = $3
                    """,
                    safe_error,
                    tenant_id,
                    job_id,
                )
                await conn.execute(
                    """
                    UPDATE documents
                    SET status = 'failed'
                    WHERE tenant_id = $1 AND id = $2
                    """,
                    tenant_id,
                    document_id,
                )

    async def get_job(self, tenant_id: str, job_id: str) -> IngestionJobRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, tenant_id, document_id, celery_task_id, status, attempts,
                       entities_extracted, relationships_created, error_message,
                       created_at, completed_at
                FROM ingestion_jobs
                WHERE tenant_id = $1 AND id = $2
                """,
                tenant_id,
                job_id,
            )
        return IngestionJobRecord(**dict(row)) if row else None

    async def get_latest_job_for_document(
        self, tenant_id: str, document_id: str
    ) -> IngestionJobRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, tenant_id, document_id, celery_task_id, status, attempts,
                       entities_extracted, relationships_created, error_message,
                       created_at, completed_at
                FROM ingestion_jobs
                WHERE tenant_id = $1 AND document_id = $2
                ORDER BY created_at DESC
                LIMIT 1
                """,
                tenant_id,
                document_id,
            )
        return IngestionJobRecord(**dict(row)) if row else None

    async def list_jobs(self, tenant_id: str, limit: int = 50) -> list[IngestionJobRecord]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, tenant_id, document_id, celery_task_id, status, attempts,
                       entities_extracted, relationships_created, error_message,
                       created_at, completed_at
                FROM ingestion_jobs
                WHERE tenant_id = $1
                ORDER BY created_at DESC
                LIMIT $2
                """,
                tenant_id,
                limit,
            )
        return [IngestionJobRecord(**dict(row)) for row in rows]

    async def list_chunks_for_document(
        self, tenant_id: str, document_id: str
    ) -> list[dict[str, Any]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT chunk_index, chunk_text, token_count
                FROM document_chunks
                WHERE tenant_id = $1 AND document_id = $2
                ORDER BY chunk_index ASC
                """,
                tenant_id,
                document_id,
            )
        return [dict(row) for row in rows]

    async def get_chunk_texts_by_keys(
        self, tenant_id: str, keys: list[tuple[str, int]]
    ) -> dict[tuple[str, int], dict[str, Any]]:
        if not keys:
            return {}
        doc_ids = list({doc_id for doc_id, _ in keys})
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT c.document_id, d.title AS document_title, c.chunk_index, c.chunk_text
                FROM document_chunks c
                JOIN documents d ON d.id = c.document_id AND d.tenant_id = c.tenant_id
                WHERE c.tenant_id = $1 AND c.document_id = ANY($2::text[])
                """,
                tenant_id,
                doc_ids,
            )
        wanted = set(keys)
        result: dict[tuple[str, int], dict[str, Any]] = {}
        for row in rows:
            pair = (row["document_id"], row["chunk_index"])
            if pair in wanted:
                result[pair] = dict(row)
        return result

    async def delete_document(self, tenant_id: str, document_id: str) -> bool:
        async with self._pool.acquire() as conn:
            deleted = await conn.execute(
                "DELETE FROM documents WHERE tenant_id = $1 AND id = $2",
                tenant_id,
                document_id,
            )
        return deleted.endswith("1")

    async def list_expired_document_ids(self, tenant_id: str) -> list[str]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id FROM documents
                WHERE tenant_id = $1 AND expires_at IS NOT NULL AND expires_at <= NOW()
                """,
                tenant_id,
            )
        return [row["id"] for row in rows]

    async def upsert_communities(
        self, tenant_id: str, communities: list[dict[str, Any]]
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "DELETE FROM graph_communities WHERE tenant_id = $1",
                    tenant_id,
                )
                if communities:
                    await conn.executemany(
                        """
                        INSERT INTO graph_communities (
                            id, tenant_id, community_key, title, summary, entity_count
                        )
                        VALUES ($1, $2, $3, $4, $5, $6)
                        """,
                        [
                            (
                                str(uuid.uuid4()),
                                tenant_id,
                                comm["community_key"],
                                comm["title"],
                                comm["summary"],
                                comm["entity_count"],
                            )
                            for comm in communities
                        ],
                    )

    async def list_communities(self, tenant_id: str) -> list[dict[str, Any]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT community_key, title, summary, entity_count, updated_at
                FROM graph_communities
                WHERE tenant_id = $1
                ORDER BY entity_count DESC, title ASC
                """,
                tenant_id,
            )
        return [dict(row) for row in rows]
