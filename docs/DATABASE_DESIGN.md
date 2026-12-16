# Database Design

The platform uses four purpose-built data stores, each owning a distinct workload and enforcing strict `tenant_id` isolation.

---

## 1. PostgreSQL (Relational Metadata, Auth, Jobs, Analytics, Audit)

### Entity-Relationship Diagram

```mermaid
erDiagram
    TENANTS ||--o{ USERS : employs
    TENANTS ||--o{ DOCUMENTS : owns
    TENANTS ||--o{ INGESTION_JOBS : tracks
    TENANTS ||--o{ QUERY_LOGS : records
    TENANTS ||--o{ AUDIT_LOGS : audits
    TENANTS ||--o{ GRAPH_COMMUNITIES : summarizes
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : splits_into
    DOCUMENTS ||--o{ INGESTION_JOBS : triggers
    USERS ||--o{ DOCUMENTS : uploads
    USERS ||--o{ QUERY_LOGS : executes
    USERS ||--o{ AUDIT_LOGS : performs

    TENANTS {
        uuid id PK
        text name
        text slug UK
        int retention_days
        timestamptz created_at
    }
    USERS {
        uuid id PK
        uuid tenant_id FK
        text email
        text password_hash
        text role
        boolean is_active
        timestamptz created_at
    }
    DOCUMENTS {
        uuid id PK
        uuid tenant_id FK
        uuid uploaded_by FK
        text title
        text source_type
        text content_hash
        text status
        int chunk_count
        timestamptz created_at
        timestamptz expires_at
    }
    DOCUMENT_CHUNKS {
        bigserial id PK
        uuid tenant_id FK
        uuid document_id FK
        int chunk_index
        text chunk_text
        text chunk_hash
        int token_count
        timestamptz created_at
    }
    INGESTION_JOBS {
        uuid id PK
        uuid tenant_id FK
        uuid document_id FK
        text celery_task_id
        text status
        int attempts
        int entities_extracted
        int relationships_created
        text error_message
        timestamptz created_at
        timestamptz completed_at
    }
    GRAPH_COMMUNITIES {
        uuid id PK
        uuid tenant_id FK
        text community_key
        text title
        text summary
        int entity_count
        timestamptz updated_at
    }
    QUERY_LOGS {
        uuid id PK
        uuid tenant_id FK
        uuid user_id FK
        text query_text
        text query_type
        text retrieval_mode
        text model_used
        boolean cache_hit
        int prompt_tokens
        int completion_tokens
        int total_tokens
        numeric estimated_cost_usd
        double latency_ms
        timestamptz created_at
    }
    AUDIT_LOGS {
        uuid id PK
        uuid tenant_id FK
        uuid user_id FK
        text action
        text resource_type
        text resource_id
        jsonb metadata
        timestamptz created_at
    }
```

### Key Constraints & Indexes
- `users`: `UNIQUE (tenant_id, email)`, `CHECK (role IN ('admin', 'editor', 'viewer'))`.
- `documents`: `UNIQUE (tenant_id, content_hash)` prevents duplicate ingestion cost per tenant; `INDEX idx_documents_tenant_created (tenant_id, created_at DESC)`.
- `document_chunks`: `UNIQUE (document_id, chunk_index)`, `INDEX idx_chunks_tenant_doc (tenant_id, document_id)` (keeps backward compatibility with `document_id`, `chunk_index`, `chunk_text` columns).
- `ingestion_jobs`: `INDEX idx_jobs_tenant_status (tenant_id, status, created_at DESC)`.
- `query_logs`: `INDEX idx_query_logs_tenant_created (tenant_id, created_at DESC)`.
- `audit_logs`: `INDEX idx_audit_logs_tenant_created (tenant_id, created_at DESC)`.

### Migration Strategy
- `backend/app/db/migrations.py` tracks applied versions in `schema_migrations (version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ)` and executes idempotent DDL statements inside a PostgreSQL transaction on startup or via `scripts/init_db.py`.

---

## 2. Neo4j (Knowledge Graph)

### Node Labels & Properties
- `:Document`: `{tenant_id, id, title, source_type, text_preview}`
- `:Chunk`: `{tenant_id, id, document_id, index, text}`
- `:Entity`: `{tenant_id, canonical_name, name, entity_type, description, community_id}`
- `:Community`: `{tenant_id, community_id, title, summary, entity_count}`

### Relationships
- `(:Document)-[:HAS_CHUNK]->(:Chunk)`
- `(:Chunk)-[:MENTIONS]->(:Entity)`
- `(:Entity)-[:RELATED_TO {relation_type, weight, document_id, tenant_id}]->(:Entity)`
- `(:Entity)-[:IN_COMMUNITY]->(:Community)`

### Constraints & Indexes
- Composite uniqueness / index constraints on `(tenant_id, id)` for `:Document`, `:Chunk`, `:Community` and `(tenant_id, canonical_name)` for `:Entity` (created via `CREATE INDEX ... IF NOT EXISTS` compatible with Neo4j 5 Community).

---

## 3. Qdrant (Vector Database)

- **Collection:** `settings.qdrant_collection_name` (default `graphrag_embeddings`), Cosine distance, vector size matching embedding dimension (1536 for `text-embedding-3-small`, configurable via `EMBEDDING_DIMENSION`).
- **Point ID:** Deterministic UUIDv5 derived from `"{tenant_id}:{document_id}:{chunk_index}"` (so upserts are 100% idempotent and valid Qdrant UUIDs).
- **Payload:**
  ```json
  {
    "tenant_id": "uuid-string",
    "document_id": "uuid-string",
    "document_title": "string",
    "chunk_index": 0,
    "chunk_text": "string",
    "chunk_id": "document_id_0"
  }
  ```
- **Payload Index:** Keyword index on `tenant_id` and `document_id` for fast filtered search and deletion.

---

## 4. Redis (Cache, Rate Limiting, Celery Broker)

| Key Pattern | Purpose | TTL |
| --- | --- | --- |
| `graphrag:corpus_ver:{tenant_id}` | Monotonic integer incremented on ingest/delete | Persistent |
| `graphrag:qcache:{tenant_id}:v{ver}:{mode}:{hash}` | Cached GraphRAG query JSON response | `CACHE_TTL_SECONDS` (default 3600s) |
| `graphrag:emb:{model}:{sha256}` | Cached chunk/query embedding vector | 86400s |
| `graphrag:rl:{tenant_id}:{window}` | Sliding-window rate limit counter | 60s |
| `celery` keys | Celery task queue and result backend | Configured per task |
