# System Architecture

## 1. Architectural Style

The platform is built as a **Modular Monolith API + Distributed Background Worker** architecture. This avoids premature microservice overhead while cleanly separating interactive query/API serving from compute-intensive document ingestion.

```mermaid
flowchart TB
    User["Enterprise User (Admin / Editor / Viewer)"]
    UI["Streamlit Frontend<br/>(Presentation Layer + HTTP Client)"]
    API["FastAPI Application<br/>(Stateless REST API, Auth/RBAC, Rate Limit)"]
    Services["Service Layer<br/>(Auth, Document, Retrieval, Graph, Analytics)"]
    Repos["Repository Layer<br/>(Postgres, Qdrant, Neo4j, Redis)"]
    Broker["Redis<br/>(Cache, Rate Limits & Celery Broker)"]
    Worker["Celery Worker<br/>(Async Ingestion, Entity Extraction, Communities)"]

    PG[("PostgreSQL<br/>Tenants, Users, Docs, Jobs, Analytics, Audit")]
    QD[("Qdrant<br/>Tenant-Filtered Vector Index")]
    NJ[("Neo4j<br/>Tenant-Scoped Knowledge Graph")]
    LLM["OpenAI / Compatible LLM API<br/>(Embeddings & Chat Completions)"]

    User --> UI
    UI -->|HTTPS / REST + Bearer JWT| API
    API --> Services
    Services --> Repos
    Repos --> PG
    Repos --> QD
    Repos --> NJ
    Repos --> Broker
    Services -->|Async Task Enqueue| Broker
    Broker --> Worker
    Worker --> Repos
    Worker --> LLM
    Services --> LLM
```

---

## 2. Request & Data Lifecycles

### 2.1 Document Ingestion Lifecycle (Asynchronous)
1. **Upload:** User uploads a file or pastes text in Streamlit → `api_client.py` sends `POST /api/v1/documents` with Bearer JWT.
2. **Auth & Validation:** FastAPI validates JWT + `editor`/`admin` role, checks file type/size, and delegates to `DocumentService`.
3. **Content Deduplication:** `DocumentService` computes SHA-256 hash of normalized text. If an identical document already exists for that `tenant_id`, it returns immediately (`deduplicated: true`) with zero embedding or LLM cost.
4. **Job Dispatch:** Otherwise, Postgres records `documents` (`status='pending'`) and `ingestion_jobs` (`status='queued'`), and enqueues `ingest_document_task` via Celery/Redis, returning `202 Accepted`.
5. **Distributed Processing:** Celery worker claims the job idempotently, parses & chunks text, batches embedding calls (reusing chunk-level cached embeddings where available), extracts and normalizes entities/relationships, upserts vectors to Qdrant (`tenant_id` payload), writes chunks/entities to Neo4j (`tenant_id` property), updates Postgres statuses, and bumps the tenant's Redis `corpus_version`.

### 2.2 Hybrid GraphRAG Query Lifecycle
```mermaid
sequenceDiagram
    participant U as User (Streamlit)
    participant API as FastAPI /query
    participant R as Redis Cache
    participant Q as Qdrant
    participant N as Neo4j
    participant L as OpenAI LLM
    participant P as PostgreSQL

    U->>API: POST /api/v1/query (JWT + question)
    API->>API: Validate JWT, RBAC & Rate Limit
    API->>R: Lookup cache (tenant_id + corpus_version + query_hash)
    alt Cache Hit
        R-->>API: Cached Answer + Citations
        API->>P: Log query_logs (cache_hit=true, tokens=0)
        API-->>U: 200 OK (Cached Response)
    else Cache Miss
        API->>API: Classify query (factual / multi-hop / global)
        API->>R: Check query embedding cache / compute via LLM
        par Parallel Retrieval
            API->>Q: Vector search (mandatory Filter: tenant_id)
            API->>N: 1-2 hop Entity/Chunk & Community query (tenant_id)
        end
        API->>API: Reciprocal Rank Fusion + Token Budget Trimming
        API->>L: Grounded synthesis prompt (strictly within budget)
        L-->>API: Answer + token usage
        API->>R: Store cached response (TTL)
        API->>P: Log query_logs (tokens, cost, latency)
        API-->>U: 200 OK (Answer, Citations, Graph Paths, Usage)
    end
```

---

## 3. Directory & Component Responsibilities

| Path | Responsibility |
| --- | --- |
| `backend/app/main.py` | FastAPI initialization, lifespan resource setup/teardown, request ID middleware, centralized exception handlers, router mounting. |
| `backend/app/core/` | Cross-cutting concerns: `config.py` (env settings), `database.py` (connection factories), `llm.py` (OpenAI client & token/cost math), `logging.py` (JSON logs + redaction), `exceptions.py` (typed errors), `security.py` (scrypt passwords, JWT, RBAC). |
| `backend/app/api/` | HTTP boundary: `dependencies.py` (auth, role checks, DI getters, rate limiter), `routes/` (thin HTTP handlers), `schemas/` (Pydantic v2 request/response DTOs). |
| `backend/app/services/` | Pure business workflows: `auth_service.py`, `document_service.py`, `retrieval_service.py`, `graph_service.py`, `analytics_service.py`. |
| `backend/app/repositories/` | Data access isolation: `tenant_repo.py`, `document_repo.py`, `analytics_repo.py`, `vector_repo.py`, `graph_repo.py`, `cache_repo.py`. All tenant scoping is enforced here. |
| `backend/app/pipeline/` | GraphRAG processing primitives: `parser.py`, `chunking.py`, `embeddings.py`, `extractor.py`, `community.py`, `ingest.py`. |
| `backend/app/workers/` | Distributed Celery app (`celery_app.py`) and retryable idempotent tasks (`tasks.py`). |
| `backend/app/db/` | Idempotent PostgreSQL schema creation and migration runner (`migrations.py`). |
| `frontend/` | Streamlit presentation layer (`streamlit_app.py`, `api_client.py`, `components/`, `pages/`) with zero direct database or business logic. |
| `infra/` | Dockerfiles for backend/worker and frontend, plus `docker-compose.yml` orchestrating all services with health checks. |

---

## 4. Security Boundaries & Data Isolation

1. **Authentication:** Every protected endpoint requires a valid HS256 JWT in `Authorization: Bearer <token>`. Passwords are hashed with per-user random salt using `hashlib.scrypt` and verified with `hmac.compare_digest`.
2. **Authorization (RBAC):**
   - `viewer`: read documents/jobs, execute queries, explore tenant graph, view own/tenant query summary.
   - `editor`: all `viewer` permissions + ingest documents, delete documents, rebuild communities.
   - `admin`: all `editor` permissions + create/manage tenant users, trigger retention purges, inspect audit logs.
3. **Defense-in-Depth Tenant Isolation:**
   - **PostgreSQL:** Every domain table carries `tenant_id` and every repository query filters explicitly by `WHERE tenant_id = $1`.
   - **Qdrant:** Every point stores `tenant_id` in payload and every search/delete passes a mandatory `models.Filter(must=[FieldCondition(key="tenant_id", ...)])`.
   - **Neo4j:** Every `Document`, `Chunk`, `Entity`, and `Community` node carries `tenant_id` and every Cypher `MATCH`/`MERGE`/`DELETE` scopes on `tenant_id: $tenant_id`.
   - **Redis:** Every cache key and rate-limit bucket is namespaced by `tenant_id`.
4. **Error & Log Safety:** Unhandled errors return opaque `500` payloads with a `request_id`. Logging redacts `authorization`, `password`, `token`, and `api_key` keys.

---

## 5. Cost Optimization Architecture

- **Content Deduplication:** Document-level SHA-256 hash avoids re-embedding and re-extracting duplicate uploads.
- **Batched Embeddings & Chunk Cache:** Embeddings are sent in batches (`batch_size=32`) and cached in Redis by `(model, chunk_sha256)`.
- **Corpus-Versioned Query Cache:** Identical queries within a tenant return cached results with 0 LLM tokens until corpus changes.
- **Query Classification & Model Routing:** Simple factual queries route to the fast/cheap model (`OPENAI_MODEL`, e.g., `gpt-4o-mini`) with small `top_k`; complex multi-hop or global queries route cleanly with targeted graph/community context.
- **Token Budget Trimming:** Context assembler enforces `MAX_CONTEXT_TOKENS` so prompt size never grows unboundedly.
