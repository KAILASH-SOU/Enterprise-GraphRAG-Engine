import json
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from app.api.dependencies import (
    get_analytics_repo,
    get_cache_repo,
    get_document_repo,
    get_graph_repo,
    get_tenant_repo,
    get_vector_repo,
)
from app.core.config import Settings
from app.main import create_app
from app.models.domain import DocumentRecord, IngestionJobRecord, TenantRecord, UserRecord
from fastapi.testclient import TestClient


class InMemoryTenantRepo:
    def __init__(self) -> None:
        self.tenants: dict[str, TenantRecord] = {}
        self.users: dict[str, UserRecord] = {}
        self.audit_logs: list[dict[str, Any]] = []

    async def get_tenant_by_slug(self, slug: str) -> TenantRecord | None:
        return next((t for t in self.tenants.values() if t.slug == slug), None)

    async def get_tenant_by_id(self, tenant_id: str) -> TenantRecord | None:
        return self.tenants.get(tenant_id)

    async def create_tenant_with_admin(
        self,
        *,
        tenant_name: str,
        tenant_slug: str,
        retention_days: int,
        email: str,
        password_hash: str,
    ) -> tuple[TenantRecord, UserRecord]:
        now = datetime.now(UTC)
        tenant = TenantRecord(
            id=str(uuid.uuid4()),
            name=tenant_name,
            slug=tenant_slug,
            retention_days=retention_days,
            created_at=now,
        )
        user = UserRecord(
            id=str(uuid.uuid4()),
            tenant_id=tenant.id,
            email=email.lower(),
            password_hash=password_hash,
            role="admin",
            is_active=True,
            created_at=now,
        )
        self.tenants[tenant.id] = tenant
        self.users[user.id] = user
        return tenant, user

    async def get_user_by_email(self, tenant_id: str, email: str) -> UserRecord | None:
        return next(
            (
                u
                for u in self.users.values()
                if u.tenant_id == tenant_id and u.email == email.lower()
            ),
            None,
        )

    async def get_user_by_id(self, tenant_id: str, user_id: str) -> UserRecord | None:
        user = self.users.get(user_id)
        return user if user and user.tenant_id == tenant_id else None

    async def create_user(
        self, *, tenant_id: str, email: str, password_hash: str, role: str
    ) -> UserRecord:
        user = UserRecord(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            email=email.lower(),
            password_hash=password_hash,
            role=role,
            is_active=True,
            created_at=datetime.now(UTC),
        )
        self.users[user.id] = user
        return user

    async def list_users(self, tenant_id: str) -> list[UserRecord]:
        return [u for u in self.users.values() if u.tenant_id == tenant_id]

    async def write_audit_log(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        action: str,
        resource_type: str,
        resource_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.audit_logs.append(
            {
                "id": str(uuid.uuid4()),
                "tenant_id": tenant_id,
                "user_id": user_id,
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "metadata": metadata or {},
                "created_at": datetime.now(UTC),
            }
        )

    async def list_audit_logs(self, tenant_id: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = [log for log in self.audit_logs if log["tenant_id"] == tenant_id]
        return list(reversed(rows))[:limit]


class InMemoryDocumentRepo:
    def __init__(self) -> None:
        self.documents: dict[str, DocumentRecord] = {}
        self.chunks: dict[str, list[dict[str, Any]]] = {}
        self.jobs: dict[str, IngestionJobRecord] = {}
        self.communities: dict[str, list[dict[str, Any]]] = {}

    async def get_by_content_hash(self, tenant_id: str, content_hash: str) -> DocumentRecord | None:
        return next(
            (
                d
                for d in self.documents.values()
                if d.tenant_id == tenant_id and d.content_hash == content_hash
            ),
            None,
        )

    async def get_document(self, tenant_id: str, document_id: str) -> DocumentRecord | None:
        doc = self.documents.get(document_id)
        return doc if doc and doc.tenant_id == tenant_id else None

    async def list_documents(self, tenant_id: str, limit: int = 50) -> list[DocumentRecord]:
        return [d for d in self.documents.values() if d.tenant_id == tenant_id][:limit]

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
        now = datetime.now(UTC)
        doc = DocumentRecord(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            uploaded_by=uploaded_by,
            title=title,
            source_type=source_type,
            content_hash=content_hash,
            status="pending",
            chunk_count=0,
            created_at=now,
            expires_at=expires_at,
        )
        job = IngestionJobRecord(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            document_id=doc.id,
            celery_task_id=None,
            status="queued",
            attempts=0,
            entities_extracted=0,
            relationships_created=0,
            error_message=None,
            created_at=now,
            completed_at=None,
        )
        self.documents[doc.id] = doc
        self.jobs[job.id] = job
        return doc, job

    async def mark_job_processing(self, tenant_id: str, job_id: str, document_id: str) -> None:
        job = self.jobs[job_id]
        self.jobs[job_id] = IngestionJobRecord(
            **{**job.__dict__, "status": "processing", "attempts": job.attempts + 1}
        )
        doc = self.documents[document_id]
        self.documents[document_id] = DocumentRecord(**{**doc.__dict__, "status": "processing"})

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
        self.chunks[document_id] = [
            {"chunk_index": idx, "chunk_text": txt, "token_count": tok}
            for idx, txt, _, tok in chunks
        ]
        doc = self.documents[document_id]
        self.documents[document_id] = DocumentRecord(
            **{**doc.__dict__, "status": "completed", "chunk_count": len(chunks)}
        )
        job = self.jobs[job_id]
        self.jobs[job_id] = IngestionJobRecord(
            **{
                **job.__dict__,
                "status": "completed",
                "entities_extracted": entities_extracted,
                "relationships_created": relationships_created,
                "completed_at": datetime.now(UTC),
            }
        )

    async def mark_job_failed(
        self, tenant_id: str, job_id: str, document_id: str, error_message: str
    ) -> None:
        job = self.jobs[job_id]
        self.jobs[job_id] = IngestionJobRecord(
            **{**job.__dict__, "status": "failed", "error_message": error_message}
        )

    async def get_job(self, tenant_id: str, job_id: str) -> IngestionJobRecord | None:
        job = self.jobs.get(job_id)
        return job if job and job.tenant_id == tenant_id else None

    async def get_latest_job_for_document(
        self, tenant_id: str, document_id: str
    ) -> IngestionJobRecord | None:
        return next(
            (
                j
                for j in self.jobs.values()
                if j.tenant_id == tenant_id and j.document_id == document_id
            ),
            None,
        )

    async def list_jobs(self, tenant_id: str, limit: int = 50) -> list[IngestionJobRecord]:
        return [j for j in self.jobs.values() if j.tenant_id == tenant_id][:limit]

    async def list_chunks_for_document(
        self, tenant_id: str, document_id: str
    ) -> list[dict[str, Any]]:
        return self.chunks.get(document_id, [])

    async def get_chunk_texts_by_keys(
        self, tenant_id: str, keys: list[tuple[str, int]]
    ) -> dict[tuple[str, int], dict[str, Any]]:
        res = {}
        for doc_id, idx in keys:
            doc = self.documents.get(doc_id)
            if not doc or doc.tenant_id != tenant_id:
                continue
            for c in self.chunks.get(doc_id, []):
                if c["chunk_index"] == idx:
                    res[(doc_id, idx)] = {
                        "document_id": doc_id,
                        "document_title": doc.title,
                        "chunk_index": idx,
                        "chunk_text": c["chunk_text"],
                    }
        return res

    async def delete_document(self, tenant_id: str, document_id: str) -> bool:
        doc = self.documents.get(document_id)
        if not doc or doc.tenant_id != tenant_id:
            return False
        self.documents.pop(document_id, None)
        self.chunks.pop(document_id, None)
        return True

    async def list_expired_document_ids(self, tenant_id: str) -> list[str]:
        now = datetime.now(UTC)
        return [
            d.id
            for d in self.documents.values()
            if d.tenant_id == tenant_id and d.expires_at is not None and d.expires_at <= now
        ]

    async def upsert_communities(self, tenant_id: str, communities: list[dict[str, Any]]) -> None:
        now = datetime.now(UTC)
        self.communities[tenant_id] = [{**c, "updated_at": now} for c in communities]

    async def list_communities(self, tenant_id: str) -> list[dict[str, Any]]:
        return self.communities.get(tenant_id, [])


class InMemoryVectorRepo:
    def __init__(self) -> None:
        self.points: list[dict[str, Any]] = []

    def upsert_document_chunks(
        self,
        *,
        tenant_id: str,
        document_id: str,
        document_title: str,
        chunks: list[tuple[int, str, list[float]]],
    ) -> int:
        self.delete_document_vectors(tenant_id=tenant_id, document_id=document_id)
        for idx, text, vec in chunks:
            self.points.append(
                {
                    "tenant_id": tenant_id,
                    "document_id": document_id,
                    "document_title": document_title,
                    "chunk_index": idx,
                    "chunk_text": text,
                    "vector": vec,
                }
            )
        return len(chunks)

    def search_similar(
        self,
        *,
        tenant_id: str,
        query_vector: list[float],
        limit: int = 5,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        matches = [
            p
            for p in self.points
            if p["tenant_id"] == tenant_id
            and (not document_ids or p["document_id"] in document_ids)
        ]
        return [
            {
                "document_id": m["document_id"],
                "document_title": m["document_title"],
                "chunk_index": m["chunk_index"],
                "chunk_text": m["chunk_text"],
                "score": 0.95,
            }
            for m in matches[:limit]
        ]

    def delete_document_vectors(self, *, tenant_id: str, document_id: str) -> None:
        self.points = [
            p
            for p in self.points
            if not (p["tenant_id"] == tenant_id and p["document_id"] == document_id)
        ]


class InMemoryGraphRepo:
    def __init__(self) -> None:
        self.entities: dict[tuple[str, str], dict[str, Any]] = {}
        self.edges: list[dict[str, Any]] = []
        self.chunk_mentions: list[tuple[str, str, int, str]] = []

    def write_document_graph(
        self,
        *,
        tenant_id: str,
        document_id: str,
        title: str,
        source_type: str,
        preview: str,
        chunks: list[tuple[int, str]],
        chunk_entities: dict[int, list[Any]],
        relationships: list[Any],
    ) -> int:
        for idx, _ in chunks:
            for ent in chunk_entities.get(idx, []):
                self.entities[(tenant_id, ent.canonical_name)] = {
                    "canonical_name": ent.canonical_name,
                    "name": ent.name,
                    "entity_type": ent.entity_type,
                    "description": ent.description,
                    "community_id": "",
                }
                self.chunk_mentions.append((tenant_id, document_id, idx, ent.canonical_name))
        for rel in relationships:
            self.edges.append(
                {
                    "tenant_id": tenant_id,
                    "document_id": document_id,
                    "source": rel.source,
                    "relation_type": rel.relation_type,
                    "target": rel.target,
                    "description": rel.description,
                }
            )
        return len(chunks) + 1

    def delete_document_graph(self, *, tenant_id: str, document_id: str) -> None:
        self.edges = [
            e
            for e in self.edges
            if not (e["tenant_id"] == tenant_id and e["document_id"] == document_id)
        ]
        self.chunk_mentions = [
            m for m in self.chunk_mentions if not (m[0] == tenant_id and m[1] == document_id)
        ]
        active = {m[3] for m in self.chunk_mentions if m[0] == tenant_id}
        for key in list(self.entities.keys()):
            if key[0] == tenant_id and key[1] not in active:
                self.entities.pop(key, None)

    def find_relevant_subgraph(
        self, *, tenant_id: str, terms: list[str], hops: int = 2, limit: int = 25
    ) -> dict[str, Any]:
        matched_keys = {
            k[1] for k in self.entities if k[0] == tenant_id and any(t in k[1] for t in terms)
        }
        triples = [
            {
                "source": self.entities[(tenant_id, e["source"])]["name"],
                "relation": e["relation_type"],
                "target": self.entities[(tenant_id, e["target"])]["name"],
                "description": e["description"],
            }
            for e in self.edges
            if e["tenant_id"] == tenant_id
            and (e["source"] in matched_keys or e["target"] in matched_keys)
        ][:limit]
        chunk_keys = [
            {"document_id": m[1], "chunk_index": m[2], "matched_entities": [m[3]]}
            for m in self.chunk_mentions
            if m[0] == tenant_id and m[3] in matched_keys
        ][:limit]
        return {"triples": triples, "chunk_keys": chunk_keys, "entities": []}

    def export_tenant_entity_graph(
        self, tenant_id: str
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        nodes = [v for k, v in self.entities.items() if k[0] == tenant_id]
        edges = [e for e in self.edges if e["tenant_id"] == tenant_id]
        return nodes, edges

    def save_communities(self, tenant_id: str, communities: list[dict[str, Any]]) -> None:
        for comm in communities:
            for member in comm["members"]:
                if (tenant_id, member) in self.entities:
                    self.entities[(tenant_id, member)]["community_id"] = comm["community_key"]

    def list_entities(
        self, tenant_id: str, search: str = "", limit: int = 50
    ) -> list[dict[str, Any]]:
        q = search.strip().lower()
        return [
            {
                **v,
                "degree": sum(
                    1
                    for e in self.edges
                    if e["tenant_id"] == tenant_id and k[1] in (e["source"], e["target"])
                ),
            }
            for k, v in self.entities.items()
            if k[0] == tenant_id and (not q or q in k[1])
        ][:limit]

    def get_subgraph(self, tenant_id: str, entity: str = "", limit: int = 50) -> dict[str, Any]:
        q = entity.strip().lower()
        edges = [
            {
                "source": self.entities[(tenant_id, e["source"])]["name"],
                "source_type": self.entities[(tenant_id, e["source"])]["entity_type"],
                "relation": e["relation_type"],
                "target": self.entities[(tenant_id, e["target"])]["name"],
                "target_type": self.entities[(tenant_id, e["target"])]["entity_type"],
            }
            for e in self.edges
            if e["tenant_id"] == tenant_id and (not q or q in e["source"] or q in e["target"])
        ][:limit]
        nodes = [
            {"name": n, "entity_type": "CONCEPT"}
            for n in {e["source"] for e in edges} | {e["target"] for e in edges}
        ]
        return {"nodes": nodes, "edges": edges}


class InMemoryCacheRepo:
    def __init__(self) -> None:
        self.versions: dict[str, int] = {}
        self.qcache: dict[str, dict[str, Any]] = {}
        self.ecache: dict[tuple[str, str], list[float]] = {}

    async def get_corpus_version(self, tenant_id: str) -> int:
        return self.versions.get(tenant_id, 1)

    async def bump_corpus_version(self, tenant_id: str) -> int:
        self.versions[tenant_id] = self.versions.get(tenant_id, 1) + 1
        return self.versions[tenant_id]

    async def get_cached_query(
        self, tenant_id: str, retrieval_mode: str, question: str
    ) -> dict[str, Any] | None:
        ver = await self.get_corpus_version(tenant_id)
        return self.qcache.get(f"{tenant_id}:v{ver}:{retrieval_mode}:{question.strip().lower()}")

    async def set_cached_query(
        self, tenant_id: str, retrieval_mode: str, question: str, payload: dict[str, Any]
    ) -> None:
        ver = await self.get_corpus_version(tenant_id)
        self.qcache[f"{tenant_id}:v{ver}:{retrieval_mode}:{question.strip().lower()}"] = payload

    async def get_cached_embedding(self, model: str, text: str) -> list[float] | None:
        return self.ecache.get((model, text))

    async def set_cached_embedding(self, model: str, text: str, embedding: list[float]) -> None:
        self.ecache[(model, text)] = embedding

    async def check_rate_limit(self, tenant_id: str, limit_per_minute: int) -> bool:
        return True


class InMemoryAnalyticsRepo:
    def __init__(self, doc_repo: InMemoryDocumentRepo) -> None:
        self.doc_repo = doc_repo
        self.logs: list[dict[str, Any]] = []

    async def record_query(self, **kwargs: Any) -> None:
        self.logs.append({"id": str(uuid.uuid4()), "created_at": datetime.now(UTC), **kwargs})

    async def get_summary(self, tenant_id: str) -> dict[str, Any]:
        docs = await self.doc_repo.list_documents(tenant_id, limit=1000)
        qlogs = [q for q in self.logs if q["tenant_id"] == tenant_id]
        hits = sum(1 for q in qlogs if q["cache_hit"])
        total = len(qlogs)
        return {
            "total_documents": len(docs),
            "total_chunks": sum(d.chunk_count for d in docs),
            "total_queries": total,
            "cache_hits": hits,
            "cache_hit_rate": round(hits / total, 4) if total else 0.0,
            "total_tokens": sum(q["total_tokens"] for q in qlogs),
            "total_cost_usd": round(sum(q["estimated_cost_usd"] for q in qlogs), 6),
            "estimated_savings_usd": 0.0,
            "p50_latency_ms": qlogs[0]["latency_ms"] if qlogs else 0.0,
            "p95_latency_ms": qlogs[0]["latency_ms"] if qlogs else 0.0,
        }

    async def list_recent_queries(self, tenant_id: str, limit: int = 25) -> list[dict[str, Any]]:
        return [q for q in reversed(self.logs) if q["tenant_id"] == tenant_id][:limit]


class FakeOpenAIClient:
    def __init__(self) -> None:
        self.chat_calls = 0
        self.embeddings = type("EmbNS", (), {"create": self._embed_create})()
        self.chat = type(
            "ChatNS", (), {"completions": type("CompNS", (), {"create": self._chat_create})()}
        )()

    async def _embed_create(self, *, input: Any, model: str) -> Any:
        items = input if isinstance(input, list) else [input]
        data = [type("Emb", (), {"embedding": [0.1, 0.2, 0.3]})() for _ in items]
        return type("Resp", (), {"data": data})()

    async def _chat_create(
        self, *, model: str, messages: list[dict[str, str]], **kwargs: Any
    ) -> Any:
        self.chat_calls += 1
        system_msg = messages[0]["content"]
        if "extract a clean knowledge graph" in system_msg:
            content = json.dumps(
                {
                    "entities": [
                        {
                            "name": "Zero Trust Policy",
                            "type": "POLICY",
                            "description": "Security rule",
                        },
                        {
                            "name": "Platform Security Team",
                            "type": "TEAM",
                            "description": "Owns policy",
                        },
                    ],
                    "relationships": [
                        {
                            "source": "Zero Trust Policy",
                            "target": "Platform Security Team",
                            "relation": "OWNED_BY",
                            "description": "Governance ownership",
                        }
                    ],
                }
            )
        else:
            content = "Platform Security Team owns the Zero Trust Policy."
        msg = type("Msg", (), {"content": content})()
        choice = type("Choice", (), {"message": msg})()
        usage = type("Usage", (), {"prompt_tokens": 120, "completion_tokens": 25})()
        return type("Resp", (), {"choices": [choice], "usage": usage})()


def _build_test_client():
    tenant_repo = InMemoryTenantRepo()
    doc_repo = InMemoryDocumentRepo()
    vector_repo = InMemoryVectorRepo()
    graph_repo = InMemoryGraphRepo()
    cache_repo = InMemoryCacheRepo()
    analytics_repo = InMemoryAnalyticsRepo(doc_repo)
    openai_client = FakeOpenAIClient()

    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        app_secret_key="integration-test-secret-key-at-least-32-chars",
        celery_task_always_eager=True,
    )

    @asynccontextmanager
    async def test_lifespan(app):
        app.state.settings = settings
        app.state.openai_client = openai_client
        app.state.metrics = {"started_at": 0.0, "requests_total": 0, "errors_total": 0}
        yield

    app = create_app(custom_lifespan=test_lifespan)
    app.dependency_overrides[get_tenant_repo] = lambda: tenant_repo
    app.dependency_overrides[get_document_repo] = lambda: doc_repo
    app.dependency_overrides[get_vector_repo] = lambda: vector_repo
    app.dependency_overrides[get_graph_repo] = lambda: graph_repo
    app.dependency_overrides[get_cache_repo] = lambda: cache_repo
    app.dependency_overrides[get_analytics_repo] = lambda: analytics_repo

    return TestClient(app), tenant_repo, doc_repo, openai_client


def test_end_to_end_multi_tenant_rbac_ingestion_query_and_cache():
    client, _, doc_repo, fake_llm = _build_test_client()
    with client:
        # 1. Health & Metrics
        assert client.get("/health").status_code == 200
        assert "graphrag_http_requests_total" in client.get("/metrics").text

        # 2. Register Tenant A admin
        reg_a = client.post(
            "/api/v1/auth/register",
            json={
                "tenant_name": "Acme Corp",
                "tenant_slug": "acme-corp",
                "email": "admin@acme.com",
                "password": "Password123!",
            },
        )
        assert reg_a.status_code == 201
        token_a_admin = reg_a.json()["access_token"]
        headers_a_admin = {"Authorization": f"Bearer {token_a_admin}"}

        # 3. Create viewer user in Tenant A and verify RBAC enforcement
        viewer_res = client.post(
            "/api/v1/auth/users",
            headers=headers_a_admin,
            json={"email": "viewer@acme.com", "password": "Password123!", "role": "viewer"},
        )
        assert viewer_res.status_code == 201
        login_viewer = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_slug": "acme-corp",
                "email": "viewer@acme.com",
                "password": "Password123!",
            },
        )
        headers_a_viewer = {"Authorization": f"Bearer {login_viewer.json()['access_token']}"}

        # Viewer cannot ingest documents or read audit logs
        assert (
            client.post(
                "/api/v1/documents",
                headers=headers_a_viewer,
                json={"title": "Blocked", "content": "Secret"},
            ).status_code
            == 403
        )
        assert (
            client.get("/api/v1/analytics/audit-logs", headers=headers_a_viewer).status_code == 403
        )

        # 4. Ingest document as Tenant A admin + test SHA-256 deduplication
        ingest_res = client.post(
            "/api/v1/documents",
            headers=headers_a_admin,
            json={
                "title": "Security Policy",
                "content": "The Zero Trust Policy is owned by the Platform Security Team.",
                "source_type": "policy",
            },
        )
        assert ingest_res.status_code == 202
        doc_id = ingest_res.json()["document_id"]
        assert ingest_res.json()["deduplicated"] is False

        dup_res = client.post(
            "/api/v1/documents",
            headers=headers_a_admin,
            json={
                "title": "Security Policy Copy",
                "content": "The Zero Trust Policy is owned by the Platform Security Team.",
            },
        )
        assert dup_res.status_code == 200
        assert dup_res.json()["deduplicated"] is True

        # 5. Rebuild communities & explore graph
        rebuild = client.post("/api/v1/graph/communities/rebuild", headers=headers_a_admin)
        assert rebuild.status_code == 200
        assert rebuild.json()["community_count"] >= 1
        assert len(client.get("/api/v1/graph/entities", headers=headers_a_viewer).json()) == 2

        # 6. Query as viewer -> cache miss, then cache hit
        q1 = client.post(
            "/api/v1/query",
            headers=headers_a_viewer,
            json={"question": "Who owns the Zero Trust Policy?"},
        )
        assert q1.status_code == 200
        body1 = q1.json()
        assert body1["usage"]["cache_hit"] is False
        assert body1["usage"]["total_tokens"] > 0
        assert len(body1["citations"]) == 1
        assert len(body1["graph_paths"]) == 1
        calls_before_cache = fake_llm.chat_calls

        q2 = client.post(
            "/api/v1/query",
            headers=headers_a_viewer,
            json={"question": "Who owns the Zero Trust Policy?"},
        )
        assert q2.status_code == 200
        assert q2.json()["usage"]["cache_hit"] is True
        assert q2.json()["usage"]["total_tokens"] == 0
        assert fake_llm.chat_calls == calls_before_cache

        # 7. Cross-tenant isolation: Register Tenant B and confirm zero leakage
        reg_b = client.post(
            "/api/v1/auth/register",
            json={
                "tenant_name": "Beta Inc",
                "tenant_slug": "beta-inc",
                "email": "admin@beta.com",
                "password": "Password123!",
            },
        )
        headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
        assert client.get("/api/v1/documents", headers=headers_b).json() == []
        assert client.get(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 404
        assert client.delete(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 404

        q_b = client.post(
            "/api/v1/query",
            headers=headers_b,
            json={"question": "Who owns the Zero Trust Policy?"},
        )
        assert q_b.status_code == 200
        assert q_b.json()["citations"] == []
        assert "No matching knowledge" in q_b.json()["answer"]

        # 8. Analytics & Audit logs for Tenant A
        summary = client.get("/api/v1/analytics/summary", headers=headers_a_admin).json()
        assert summary["total_documents"] == 1
        assert summary["total_queries"] == 2
        assert summary["cache_hits"] == 1
        audit_logs = client.get("/api/v1/analytics/audit-logs", headers=headers_a_admin).json()
        assert len(audit_logs) >= 3

        # 9. Retention purge & delete
        doc = doc_repo.documents[doc_id]
        doc_repo.documents[doc_id] = DocumentRecord(
            **{**doc.__dict__, "expires_at": datetime.now(UTC) - timedelta(days=1)}
        )
        purge_res = client.post("/api/v1/documents/retention/purge", headers=headers_a_admin)
        assert purge_res.status_code == 200
        assert purge_res.json()["purged_count"] == 1
        assert client.get("/api/v1/documents", headers=headers_a_admin).json() == []
