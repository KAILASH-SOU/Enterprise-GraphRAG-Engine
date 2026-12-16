# Product Requirements Document (PRD)

**Product Name:** Enterprise GraphRAG Engine  
**Version:** 1.0.0  
**Status:** Approved for Architecture & Implementation  

---

## 1. Problem Statement & Background

Enterprises accumulate critical knowledge across heterogeneous documents, reports, policies, technical specifications, and internal wikis. Conventional vector-only Retrieval-Augmented Generation (RAG) systems match isolated text chunks by semantic similarity, which causes four major operational failures in enterprise deployments:

1. **Weak multi-hop reasoning:** Vector similarity alone struggles to connect facts spread across separate documents (e.g., *Project A → owned by Team B → governed by Policy C*).
2. **High operational costs:** Unbounded context injection, repeated embedding of identical documents, uncached repeated queries, and sending simple lookups to expensive flagship models inflate LLM spend.
3. **Security & tenant leakage risk:** Shared vector indices or missing backend authorization risk exposing confidential records across organizations or user privilege levels.
4. **Operational fragility:** Synchronous document ingestion blocks API workers, lacks retry/idempotency guarantees, and provides no visibility into pipeline health, latency, or token spend.

**Goal:** Build a secure, multi-tenant, cost-optimized, horizontally scalable **Enterprise Distributed GraphRAG Platform** that combines vector search (Qdrant), knowledge graph traversal (Neo4j), relational metadata/audit storage (PostgreSQL), caching & message brokering (Redis + Celery), FastAPI backend services, and a Streamlit presentation UI.

---

## 2. Target Users & Personas

| Persona | Role | Primary Needs |
| --- | --- | --- |
| **Tenant Admin** | `admin` | Manage organization users & roles, configure retention policies, monitor token/cost analytics, inspect security audit logs. |
| **Knowledge Editor** | `editor` | Upload/ingest enterprise documents, monitor background indexing jobs, trigger graph community rebuilds, delete obsolete documents. |
| **Enterprise Analyst / Reader** | `viewer` | Ask complex natural-language questions, inspect multi-hop graph paths & source citations, explore entities/communities within authorized tenant scope. |
| **Platform / DevOps Engineer** | Operator | Deploy containerized services, monitor `/health`, `/ready`, `/metrics`, tune worker concurrency, run CI/CD pipelines. |

---

## 3. Scope Classification

### 3.1 Explicit In-Scope Requirements (MVP → Production-Ready Core)
- **Multi-Tenant Authentication & RBAC:** JWT-based authentication, tenant registration/onboarding, role enforcement (`admin`, `editor`, `viewer`), strict backend tenant isolation across PostgreSQL, Qdrant, Neo4j, and Redis.
- **Asynchronous Document Ingestion Pipeline:** Upload text, Markdown, JSON, CSV, and PDF files; SHA-256 content deduplication; chunking; batched embeddings; LLM-assisted entity & relationship extraction with normalization/deduplication; Neo4j graph construction; Qdrant vector indexing; Celery/Redis background job tracking with idempotency and retries.
- **Graph Community Detection & Summarization:** Detect entity communities per tenant and generate precomputed summaries to reduce token usage for broad thematic queries.
- **Hybrid GraphRAG Query & Reasoning:** Query classification (`factual_lookup`, `multi_hop_relational`, `global_summary`), Redis query/embedding caching, tenant-scoped vector search + 1–2 hop Neo4j graph traversal, Reciprocal Rank Fusion (RRF), token-budget context optimization, grounded LLM synthesis with inline citations and explainable graph paths.
- **Cost, Usage & Observability Analytics:** Track prompt/completion tokens, estimated USD cost, cache hit rates, p50/p95 query latency, ingestion job metrics, structured JSON logging, centralized error handling, audit logging, and Redis rate limiting.
- **Data Lifecycle & Retention:** Hard deletion across PostgreSQL, Qdrant, and Neo4j; configurable tenant retention purge.
- **Presentation UI:** Multi-page Streamlit app communicating strictly over HTTP via a dedicated API client (`frontend/api_client.py`) with loading, empty, success, and error states.
- **Containerization & CI/CD:** Dockerfiles, `docker-compose.yml` (FastAPI, Celery worker, Streamlit, PostgreSQL, Neo4j, Qdrant, Redis), GitHub Actions CI, and provider-neutral CD workflow.

### 3.2 Reasonable Assumptions
1. OpenAI (or any OpenAI-compatible API endpoint via `OPENAI_BASE_URL` if configured) is used for embeddings (`text-embedding-3-small`) and chat/extraction (`gpt-4o-mini` / configurable model routing).
2. Neo4j Community Edition is used in Docker Compose, so community detection runs cleanly in Python over Neo4j adjacency exports rather than requiring enterprise Neo4j GDS plugins.
3. Initial tenant onboarding supports self-service organization + first admin signup for local/demo usability, while subsequent user invitations/creations require an authenticated `admin`.
4. Single-node Docker Compose provides full local distributed topology (API + Celery worker + 4 backing stores); horizontal scaling in cloud/K8s adds API and worker replicas without code changes because API and workers are stateless.

### 3.3 Out of Scope (Explicitly Deferred)
- Real-time bidirectional connectors to external SaaS (SharePoint, Slack, Google Drive, Jira).
- Fine-tuning custom embedding or LLM weights.
- Live cloud infrastructure provisioning or deployment without explicit user authorization.
- Complex distributed tracing backends (e.g., Jaeger/Tempo clusters) beyond structured request IDs and Prometheus-compatible metrics.

---

## 4. User Stories & Acceptance Criteria

### Epic 1: Multi-Tenancy, Authentication & RBAC
- **US-1.1 (Tenant Onboarding):** As an organization admin, I can register a new tenant workspace and admin account so my organization's data is isolated from all other tenants.
  - *AC:* `POST /api/v1/auth/register` creates a tenant and `admin` user with salted `scrypt` password hash, logs an audit event, and returns a signed JWT containing `user_id`, `tenant_id`, and `role`.
- **US-1.2 (Role Enforcement):** As a security engineer, I need `viewer` users blocked from ingesting/deleting documents or viewing admin audit logs.
  - *AC:* Viewer requests to `POST /api/v1/documents`, `DELETE /api/v1/documents/{id}`, `POST /api/v1/users`, or `GET /api/v1/audit-logs` return `403 Forbidden`.
- **US-1.3 (Cross-Tenant Isolation):** As a tenant user, I must never retrieve chunks, vectors, entities, or job statuses belonging to another tenant.
  - *AC:* Automated cross-tenant isolation tests confirm Tenant B receives `404`/`403` on Tenant A document IDs and zero Tenant A chunks/entities in vector, graph, or cached query responses.

### Epic 2: Cost-Optimized Asynchronous Ingestion
- **US-2.1 (Document Ingestion & Deduplication):** As an editor, I can upload documents (`.txt`, `.md`, `.csv`, `.json`, `.pdf`) or submit raw text and track ingestion asynchronously.
  - *AC:* `POST /api/v1/documents` validates size/format, computes SHA-256 hash, returns existing document/deduplicated status if identical content already exists for the tenant, or enqueues a Celery job and returns `202 Accepted` with `job_id`.
- **US-2.2 (Knowledge Graph & Vector Indexing):** As a knowledge engineer, I want each ingested document chunked, batch-embedded, indexed in Qdrant with `tenant_id` payload, and extracted into normalized Neo4j `Entity` and relationship edges.
  - *AC:* Completed jobs record `chunk_count`, `vectors_stored`, `entities_extracted`, and `relationships_created` in PostgreSQL `ingestion_jobs` and create tenant-scoped Neo4j and Qdrant records.
- **US-2.3 (Document Deletion & Retention):** As an editor or admin, I can delete a document and purge expired documents so stale or sensitive data is removed from all stores.
  - *AC:* Deleting a document removes rows in PostgreSQL, vectors in Qdrant, and document/chunk/orphaned entity nodes in Neo4j, and records an audit log entry.

### Epic 3: Hybrid GraphRAG Query & Cost Optimization
- **US-3.1 (Multi-Hop Hybrid Retrieval):** As an analyst, I can ask natural-language questions and receive grounded answers combining Qdrant semantic matches, Neo4j multi-hop paths, and community summaries.
  - *AC:* `POST /api/v1/query` executes query classification, checks Redis cache, runs hybrid retrieval when cache misses, trims context to token budget, generates a cited answer, and returns `citations`, `graph_paths`, and `usage` metadata.
- **US-3.2 (Query Caching & Invalidation):** As a platform owner, repeated identical queries within a tenant should hit Redis cache at zero LLM cost and invalidate when the tenant corpus changes.
  - *AC:* Second identical query returns `cache_hit: true` and `total_tokens: 0`; ingesting or deleting a document increments tenant `corpus_version` so stale answers are not served.

### Epic 4: Observability, Analytics & Presentation UI
- **US-4.1 (Usage & Cost Dashboard):** As a tenant admin, I can view token consumption, estimated cost, cache hit rate, and p50/p95 query latency.
  - *AC:* `GET /api/v1/analytics/summary` returns accurate aggregates computed from `query_logs` and `ingestion_jobs` for the authenticated tenant.
- **US-4.2 (Streamlit Workspace):** As an end user, I can log in, upload documents, monitor jobs, ask GraphRAG questions with visual explanations, explore entities, and inspect analytics through Streamlit without any direct DB access in the UI.
  - *AC:* All Streamlit pages call `frontend/api_client.py` over HTTP and handle loading, empty, success, and error states cleanly.

---

## 5. Non-Functional Requirements & Target Baselines

| Category | Requirement / Target |
| --- | --- |
| **Security** | Salted `scrypt` passwords, HS256 JWT auth, restricted CORS, parameterized SQL/Cypher, payload-filtered Qdrant queries, non-root Docker users, no secrets in logs or repo. |
| **Reliability** | Idempotent Celery tasks with retry backoff, graceful degradation when Redis cache/rate-limiter is unavailable, `/health` and `/ready` checks, graceful lifespan shutdown. |
| **Performance** | Cached query p95 < 50 ms; uncached retrieval (excluding external LLM round-trip) < 250 ms; batched embeddings to minimize API round-trips. |
| **Cost Efficiency** | Content-hash deduplication avoids 100% of duplicate embedding/extraction cost; Redis query cache serves repeated queries at 0 LLM tokens; context budget caps prompt tokens per query. |
| **Maintainability** | Modular monolith (`api` → `services` → `repositories` → `db`), Ruff clean, type-hinted Python 3.11+, comprehensive `pytest` unit/integration/E2E suite. |

---

## 6. Technical Risks & Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| External OpenAI rate limits / transient errors | Failed ingestion or queries | Configurable timeouts, exponential retry in Celery ingestion tasks, clean `502`/`503` error mapping without leaking internals. |
| Partial write inconsistency across Postgres / Qdrant / Neo4j | Orphaned vectors or missing graph nodes | Deterministic chunk IDs (`{tenant_id}:{document_id}:{index}`), idempotent `MERGE` in Neo4j & `upsert` in Qdrant, transaction-tracked Postgres job status, compensating delete cleanup. |
| LLM extracting noisy/duplicate entities | Fragmented graph | Canonical normalization (`strip`, lowercase canonical key, type normalization) + Neo4j `MERGE` + confidence/edge deduplication. |
| Existing partial codebase compatibility | Breaking existing unit tests | Keep existing core module exports (`Settings`, `load_settings`, `chunk_text`, `get_embedding`, `ingest_document`) backward-compatible while extending cleanly. |
