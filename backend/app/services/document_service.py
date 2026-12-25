from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import Settings
from app.core.exceptions import NotFoundError, PayloadTooLargeError, ValidationError
from app.core.security import assert_role
from app.pipeline.ingest import run_enterprise_ingestion
from app.pipeline.parser import compute_content_hash, extract_text_from_upload
from app.repositories.cache_repo import CacheRepository
from app.repositories.document_repo import DocumentRepository
from app.repositories.graph_repo import GraphRepository
from app.repositories.tenant_repo import TenantRepository
from app.repositories.vector_repo import PineconeVectorRepository, VectorRepository


class DocumentService:
    """Orchestrates document validation, deduplication, async dispatch, and retention cleanup."""

    def __init__(
        self,
        *,
        settings: Settings,
        document_repo: DocumentRepository,
        tenant_repo: TenantRepository,
        vector_repo: VectorRepository | PineconeVectorRepository,
        graph_repo: GraphRepository,
        cache_repo: CacheRepository,
        openai_client: Any,
        task_dispatcher: Callable[[dict[str, Any]], str] | None = None,
    ) -> None:
        self._settings = settings
        self._doc_repo = document_repo
        self._tenant_repo = tenant_repo
        self._vector_repo = vector_repo
        self._graph_repo = graph_repo
        self._cache_repo = cache_repo
        self._openai_client = openai_client
        self._task_dispatcher = task_dispatcher

    async def submit_text_document(
        self,
        *,
        tenant_id: str,
        user_id: str,
        user_role: str,
        title: str,
        content: str,
        source_type: str = "text",
    ) -> dict[str, Any]:
        assert_role(user_role, ("admin", "editor"))
        clean_title = title.strip()
        if not clean_title:
            raise ValidationError("Document title must not be empty.")
        if not content or not content.strip():
            raise ValidationError("Document content must not be empty.")
        if len(content.encode("utf-8")) > self._settings.max_upload_bytes:
            raise PayloadTooLargeError("Document exceeds maximum allowed upload size.")

        content_hash = compute_content_hash(content)
        existing = await self._doc_repo.get_by_content_hash(tenant_id, content_hash)
        if existing is not None:
            latest_job = await self._doc_repo.get_latest_job_for_document(tenant_id, existing.id)
            return {
                "document_id": existing.id,
                "job_id": latest_job.id if latest_job else "",
                "status": existing.status,
                "deduplicated": True,
                "message": "Identical document already indexed; skipped redundant processing.",
            }

        tenant = await self._tenant_repo.get_tenant_by_id(tenant_id)
        retention_days = tenant.retention_days if tenant else 365
        expires_at = datetime.now(UTC) + timedelta(days=retention_days)

        doc, job = await self._doc_repo.create_document_and_job(
            tenant_id=tenant_id,
            uploaded_by=user_id,
            title=clean_title,
            source_type=source_type.strip() or "text",
            content_hash=content_hash,
            expires_at=expires_at,
        )

        await self._tenant_repo.write_audit_log(
            tenant_id=tenant_id,
            user_id=user_id,
            action="document.submit",
            resource_type="document",
            resource_id=doc.id,
            metadata={"title": clean_title, "source_type": doc.source_type, "job_id": job.id},
        )

        if self._settings.celery_task_always_eager or self._task_dispatcher is None:
            await run_enterprise_ingestion(
                tenant_id=tenant_id,
                document_id=doc.id,
                job_id=job.id,
                title=doc.title,
                source_type=doc.source_type,
                text=content,
                settings=self._settings,
                document_repo=self._doc_repo,
                vector_repo=self._vector_repo,
                graph_repo=self._graph_repo,
                cache_repo=self._cache_repo,
                openai_client=self._openai_client,
            )
            return {
                "document_id": doc.id,
                "job_id": job.id,
                "status": "completed",
                "deduplicated": False,
                "message": "Document processed and indexed.",
            }

        celery_id = self._task_dispatcher(
            {
                "tenant_id": tenant_id,
                "document_id": doc.id,
                "job_id": job.id,
                "title": doc.title,
                "source_type": doc.source_type,
                "text": content,
            }
        )
        await self._doc_repo.set_job_celery_id(tenant_id, job.id, celery_id)

        return {
            "document_id": doc.id,
            "job_id": job.id,
            "status": "queued",
            "deduplicated": False,
            "message": "Document accepted for background ingestion.",
        }

    async def submit_file_upload(
        self,
        *,
        tenant_id: str,
        user_id: str,
        user_role: str,
        filename: str,
        raw_bytes: bytes,
    ) -> dict[str, Any]:
        assert_role(user_role, ("admin", "editor"))
        if len(raw_bytes) > self._settings.max_upload_bytes:
            raise PayloadTooLargeError("Uploaded file exceeds maximum allowed size.")
        text, source_type = extract_text_from_upload(filename, raw_bytes)
        return await self.submit_text_document(
            tenant_id=tenant_id,
            user_id=user_id,
            user_role=user_role,
            title=filename,
            content=text,
            source_type=source_type,
        )

    async def list_documents(self, tenant_id: str, limit: int = 50) -> list[dict[str, Any]]:
        docs = await self._doc_repo.list_documents(tenant_id, limit=limit)
        return [
            {
                "id": d.id,
                "title": d.title,
                "source_type": d.source_type,
                "status": d.status,
                "chunk_count": d.chunk_count,
                "created_at": d.created_at,
                "expires_at": d.expires_at,
            }
            for d in docs
        ]

    async def get_document_detail(self, tenant_id: str, document_id: str) -> dict[str, Any]:
        doc = await self._doc_repo.get_document(tenant_id, document_id)
        if doc is None:
            raise NotFoundError("Document not found.")
        chunks = await self._doc_repo.list_chunks_for_document(tenant_id, document_id)
        return {
            "id": doc.id,
            "title": doc.title,
            "source_type": doc.source_type,
            "status": doc.status,
            "chunk_count": doc.chunk_count,
            "created_at": doc.created_at,
            "expires_at": doc.expires_at,
            "chunks": chunks,
        }

    async def delete_document(
        self, *, tenant_id: str, user_id: str, user_role: str, document_id: str
    ) -> dict[str, Any]:
        assert_role(user_role, ("admin", "editor"))
        doc = await self._doc_repo.get_document(tenant_id, document_id)
        if doc is None:
            raise NotFoundError("Document not found.")

        self._vector_repo.delete_document_vectors(tenant_id=tenant_id, document_id=document_id)
        self._graph_repo.delete_document_graph(tenant_id=tenant_id, document_id=document_id)
        await self._doc_repo.delete_document(tenant_id, document_id)
        await self._cache_repo.bump_corpus_version(tenant_id)
        await self._tenant_repo.write_audit_log(
            tenant_id=tenant_id,
            user_id=user_id,
            action="document.delete",
            resource_type="document",
            resource_id=document_id,
            metadata={"title": doc.title},
        )
        return {"deleted": True, "document_id": document_id}

    async def purge_expired_documents(
        self, *, tenant_id: str, user_id: str, user_role: str
    ) -> dict[str, int]:
        assert_role(user_role, ("admin",))
        expired_ids = await self._doc_repo.list_expired_document_ids(tenant_id)
        for doc_id in expired_ids:
            self._vector_repo.delete_document_vectors(tenant_id=tenant_id, document_id=doc_id)
            self._graph_repo.delete_document_graph(tenant_id=tenant_id, document_id=doc_id)
            await self._doc_repo.delete_document(tenant_id, doc_id)
        if expired_ids:
            await self._cache_repo.bump_corpus_version(tenant_id)
        await self._tenant_repo.write_audit_log(
            tenant_id=tenant_id,
            user_id=user_id,
            action="document.retention_purge",
            resource_type="document",
            metadata={"purged_count": len(expired_ids)},
        )
        return {"purged_count": len(expired_ids)}

    async def get_job(self, tenant_id: str, job_id: str) -> dict[str, Any]:
        job = await self._doc_repo.get_job(tenant_id, job_id)
        if job is None:
            raise NotFoundError("Ingestion job not found.")
        return {
            "id": job.id,
            "document_id": job.document_id,
            "status": job.status,
            "attempts": job.attempts,
            "entities_extracted": job.entities_extracted,
            "relationships_created": job.relationships_created,
            "error_message": job.error_message,
            "created_at": job.created_at,
            "completed_at": job.completed_at,
        }

    async def list_jobs(self, tenant_id: str, limit: int = 50) -> list[dict[str, Any]]:
        jobs = await self._doc_repo.list_jobs(tenant_id, limit=limit)
        return [
            {
                "id": j.id,
                "document_id": j.document_id,
                "status": j.status,
                "attempts": j.attempts,
                "entities_extracted": j.entities_extracted,
                "relationships_created": j.relationships_created,
                "error_message": j.error_message,
                "created_at": j.created_at,
                "completed_at": j.completed_at,
            }
            for j in jobs
        ]
