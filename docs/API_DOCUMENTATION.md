# API Documentation

Base URL prefix for business APIs: `/api/v1`  
Interactive OpenAPI / Swagger UI: `/docs`  
ReDoc UI: `/redoc`  

All authenticated endpoints require:
`Authorization: Bearer <access_token>`

Standard error envelope:
```json
{
  "error": {
    "code": "forbidden",
    "message": "Insufficient permissions for this action.",
    "request_id": "8f21b3a9..."
  }
}
```

---

## 1. Health & Observability

| Method | Endpoint | Auth | Description | Status Codes |
| --- | --- | --- | --- | --- |
| `GET` | `/` | Public | Service banner | `200` |
| `GET` | `/health` | Public | Liveness probe | `200` |
| `GET` | `/ready` | Public | Readiness probe checking Postgres, Neo4j, Qdrant, Redis | `200`, `503` |
| `GET` | `/metrics` | Public | Lightweight Prometheus-formatted operational counters | `200` |

---

## 2. Authentication & Tenant Users (`/api/v1/auth`)

### `POST /api/v1/auth/register`
Registers a new tenant workspace and its initial `admin` user.
- **Request:**
  ```json
  {
    "tenant_name": "Acme Corp",
    "tenant_slug": "acme-corp",
    "email": "admin@acme.com",
    "password": "StrongPassword123!",
    "retention_days": 365
  }
  ```
- **Response (`201 Created`):**
  ```json
  {
    "access_token": "eyJ...",
    "token_type": "bearer",
    "user": {
      "id": "uuid",
      "tenant_id": "uuid",
      "email": "admin@acme.com",
      "role": "admin",
      "is_active": true
    },
    "tenant": {
      "id": "uuid",
      "name": "Acme Corp",
      "slug": "acme-corp",
      "retention_days": 365
    }
  }
  ```
- **Errors:** `409 Conflict` (slug already exists), `422 Unprocessable Entity`.

### `POST /api/v1/auth/login`
Authenticates an existing tenant user (`tenant_slug`, `email`, `password`).
- **Response (`200 OK`):** Same token payload as `/register`.
- **Errors:** `401 Unauthorized`.

### `GET /api/v1/auth/me`
Returns authenticated user and tenant details. (`200 OK`, `401 Unauthorized`).

### `POST /api/v1/auth/users`
Creates an additional user inside the caller's tenant (`admin` role required).
- **Request:** `{"email": "analyst@acme.com", "password": "...", "role": "viewer"}`
- **Status Codes:** `201`, `401`, `403`, `409`, `422`.

### `GET /api/v1/auth/users`
Lists users belonging to the caller's tenant (`admin` role required). (`200`, `401`, `403`).

---

## 3. Documents & Ingestion Jobs (`/api/v1/documents`)

### `POST /api/v1/documents`
Ingests text directly (`application/json` at `/api/v1/documents/text`) or multipart file upload (`POST /api/v1/documents/upload` for `.txt`, `.md`, `.csv`, `.json`, `.pdf`). Requires `editor` or `admin`.
- **JSON Request (`POST /api/v1/documents`):**
  ```json
  {
    "title": "Q4 Security Policy",
    "content": "Full document text...",
    "source_type": "policy"
  }
  ```
- **Response (`202 Accepted` or `200 OK` when deduplicated):**
  ```json
  {
    "document_id": "uuid",
    "job_id": "uuid",
    "status": "queued",
    "deduplicated": false,
    "message": "Document accepted for background ingestion."
  }
  ```
- **Errors:** `400`, `401`, `403`, `413 Payload Too Large`, `422`, `429`.

### `GET /api/v1/documents`
Lists documents owned by the authenticated tenant (`viewer`+). (`200 OK`).

### `GET /api/v1/documents/{document_id}`
Retrieves document metadata and chunks for the tenant (`viewer`+). (`200`, `404`).

### `DELETE /api/v1/documents/{document_id}`
Deletes a document from PostgreSQL, Qdrant, and Neo4j and bumps corpus version (`editor` or `admin`). (`200`, `403`, `404`).

### `POST /api/v1/documents/retention/purge`
Purges documents past `expires_at` for the caller's tenant (`admin` only). (`200`, `403`).

### `GET /api/v1/documents/jobs/{job_id}` & `GET /api/v1/documents/jobs`
Retrieves status and metrics (`attempts`, `entities_extracted`, `relationships_created`, `error_message`) for tenant ingestion jobs (`viewer`+). (`200`, `404`).

---

## 4. Hybrid GraphRAG Query (`/api/v1/query`)

### `POST /api/v1/query`
Answers a natural-language question scoped strictly to the caller's tenant (`viewer`+).
- **Request:**
  ```json
  {
    "question": "Which team owns the Data Governance Policy and what systems does it cover?",
    "retrieval_mode": "auto",
    "top_k": 5,
    "use_cache": true
  }
  ```
  (`retrieval_mode`: `auto` | `hybrid` | `vector` | `graph` | `global`)
- **Response (`200 OK`):**
  ```json
  {
    "answer": "According to...",
    "query_type": "multi_hop_relational",
    "retrieval_mode_used": "hybrid",
    "citations": [
      {
        "document_id": "uuid",
        "document_title": "Data Governance Policy",
        "chunk_index": 1,
        "snippet": "...",
        "score": 0.91,
        "source": "hybrid"
      }
    ],
    "graph_paths": [
      {
        "source": "Data Governance Policy",
        "relation": "OWNED_BY",
        "target": "Security Engineering Team"
      }
    ],
    "communities_used": ["Security & Governance"],
    "usage": {
      "prompt_tokens": 640,
      "completion_tokens": 115,
      "total_tokens": 755,
      "estimated_cost_usd": 0.000165,
      "cache_hit": false,
      "model_used": "gpt-4o-mini",
      "latency_ms": 412.5
    }
  }
  ```
- **Errors:** `401`, `422`, `429`, `502 Bad Gateway` (upstream LLM failure).

---

## 5. Knowledge Graph Explorer (`/api/v1/graph`)

- `GET /api/v1/graph/entities?limit=50&search=` — Lists normalized entities and degree counts for the tenant (`viewer`+).
- `GET /api/v1/graph/subgraph?entity=&hops=2&limit=50` — Returns nodes & edges for graph visualization (`viewer`+).
- `GET /api/v1/graph/communities` — Lists precomputed graph communities and summaries (`viewer`+).
- `POST /api/v1/graph/communities/rebuild` — Recomputes community clusters and summaries for the tenant (`editor`+).

---

## 6. Analytics & Audit Logs (`/api/v1/analytics`)

- `GET /api/v1/analytics/summary` — Returns total documents, chunks, queries, cache hit rate, total tokens, estimated USD cost, estimated savings from cache, p50/p95 latency (`viewer`+).
- `GET /api/v1/analytics/queries?limit=25` — Lists recent tenant query logs (`viewer`+).
- `GET /api/v1/analytics/audit-logs?limit=50` — Lists tenant security audit logs (`admin` only).
