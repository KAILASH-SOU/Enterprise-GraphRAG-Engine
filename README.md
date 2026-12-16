# Enterprise GraphRAG Engine

A secure, multi-tenant, cost-optimized, distributed **Graph-based Retrieval-Augmented Generation (GraphRAG)** platform combining **Qdrant** semantic vector search, **Neo4j** multi-hop knowledge graphs, **PostgreSQL** relational/audit metadata, **Redis** caching & rate limiting, **Celery** background workers, **FastAPI**, and **Streamlit**.

---

## Problem Being Solved

Traditional vector-only RAG systems struggle with multi-hop reasoning across disconnected documents, incur high LLM costs from uncached/unbounded context prompts, and lack strict multi-tenant data isolation and asynchronous ingestion reliability. Enterprise GraphRAG Engine solves these challenges with:

- **Hybrid Vector + Knowledge Graph + Community Retrieval:** Combines Qdrant semantic matches, 1–2 hop Neo4j entity traversal, and label-propagated community summaries via Reciprocal Rank Fusion (RRF).
- **Cost Optimization:** SHA-256 document deduplication, batched + Redis-cached chunk embeddings, corpus-versioned Redis query caching (0 LLM tokens on cache hits), query classification/routing, and token-budget context trimming.
- **Enterprise Security & Multi-Tenancy:** Salted `scrypt` passwords, HS256 JWT authentication, RBAC (`admin`, `editor`, `viewer`), strict `tenant_id` filtering across PostgreSQL, Qdrant, Neo4j, and Redis, sliding-window rate limiting, retention purges, and security audit logs.
- **Distributed Scalability & Observability:** Non-blocking Celery/Redis ingestion workers, structured JSON logging with `X-Request-ID`, `/health`, `/ready`, `/metrics`, and per-query token/cost/latency analytics.

---

## Technology Stack

- **Frontend:** Python, Streamlit, dedicated `httpx` API client (`frontend/api_client.py`)
- **Backend:** Python 3.11+, FastAPI, Pydantic v2, Uvicorn
- **Databases & Broker:** PostgreSQL (`asyncpg`), Neo4j 5, Qdrant, Redis, Celery
- **AI / Parsing:** OpenAI SDK (or OpenAI-compatible `OPENAI_BASE_URL`), `pypdf`
- **Quality & Infra:** `pytest`, `pytest-asyncio`, `ruff`, `mypy`, Docker, Docker Compose, GitHub Actions

---

## Project Structure

```text
Enterprise-GraphRAG-Engine/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, lifespan, middleware, exception handlers
│   │   ├── api/                 # Dependencies, routes, Pydantic schemas
│   │   ├── core/                # Config, DB factories, LLM cost helper, logging, security, errors
│   │   ├── db/                  # Idempotent PostgreSQL/Qdrant/Neo4j schema bootstrap
│   │   ├── models/              # Internal domain dataclasses
│   │   ├── pipeline/            # Parser, chunker, batch embeddings, extractor, communities, ingest
│   │   ├── repositories/        # Tenant-scoped Postgres, Qdrant, Neo4j, Redis data access
│   │   ├── services/            # Auth, Document, Retrieval, Graph, Analytics workflows
│   │   └── workers/             # Celery app and retryable background ingestion tasks
│   └── tests/                   # Unit, integration, and frontend E2E tests
├── frontend/
│   ├── streamlit_app.py         # Workspace entrypoint & auth gate
│   ├── api_client.py            # HTTP client for FastAPI
│   ├── components/              # Auth panel, citations/graph paths, analytics charts
│   └── pages/                   # Ask GraphRAG, Documents & Jobs, Knowledge Graph, Analytics & Admin
├── docs/                        # PRD, Architecture, DB Design, API Docs, Testing, Deployment
├── infra/                       # Dockerfiles and Docker Compose stack
├── scripts/                     # DB init & concurrent latency benchmark
└── .github/workflows/           # CI and manual-approval release workflows
```

---

## Local Setup (Non-Docker Development)

### Prerequisites
- Python 3.11+ and `uv` (or `pip`)
- Running PostgreSQL, Neo4j, Qdrant, and Redis instances (you can run only the datastores via Docker Compose: `docker compose -f infra/docker-compose.yml up -d postgres neo4j qdrant redis`)

### 1. Install Dependencies
```bash
uv sync --extra dev
```

### 2. Configure Environment Variables
```bash
cp .env.example .env
# Edit .env and set OPENAI_API_KEY, NEO4J_PASSWORD, APP_SECRET_KEY, etc.
# For single-process local dev without a separate Celery worker, set:
# CELERY_TASK_ALWAYS_EAGER=true
```

### 3. Initialize Databases & Indexes
```bash
set -a && source .env && set +a
.venv/bin/python scripts/init_db.py
```

### 4. Run Backend, Worker, and Frontend
In separate terminals (with `.env` exported):
```bash
# Terminal 1 — FastAPI Backend
PYTHONPATH=backend .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2 — Celery Worker (skip if CELERY_TASK_ALWAYS_EAGER=true)
PYTHONPATH=backend .venv/bin/celery -A app.workers.celery_app worker --loglevel=info

# Terminal 3 — Streamlit Frontend
.venv/bin/streamlit run frontend/streamlit_app.py --server.port 8501
```

Open:
- **Streamlit UI:** http://localhost:8501
- **Swagger / OpenAPI Docs:** http://localhost:8000/docs

---

## Docker Setup (Complete Stack)

```bash
cp .env.example .env
# Set OPENAI_API_KEY and APP_SECRET_KEY in .env
docker compose -f infra/docker-compose.yml up --build -d
```

To stop:
```bash
docker compose -f infra/docker-compose.yml down
```

---

## Running Tests & Quality Checks

```bash
.venv/bin/pytest -v
.venv/bin/ruff check backend frontend scripts
.venv/bin/ruff format --check backend frontend scripts
.venv/bin/mypy backend/app frontend
```

---

## Documentation Index

- [Product Requirements](docs/PRODUCT_REQUIREMENTS.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [Database Design](docs/DATABASE_DESIGN.md)
- [API Documentation](docs/API_DOCUMENTATION.md)
- [Testing Guide](docs/TESTING.md)
- [Deployment Guide](docs/DEPLOYMENT.md)

---

## Known Limitations & Future Improvements

- **Known Limitations:** Automated CI tests verify API/pipeline behavior against in-memory repository doubles and mocked OpenAI clients rather than live database containers; Neo4j Community Edition is assumed, so community clustering runs in Python rather than Neo4j GDS; Playwright browser tests are not included (`AppTest` is used for Streamlit).
- **Future Improvements:** Add live Testcontainers integration jobs in CI, add external SaaS connectors (Confluence, SharePoint, Google Drive), and support hybrid sparse+dense BM25 vector fusion in Qdrant.
