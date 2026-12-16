# Testing & Quality Assurance Guide

## 1. Test Pyramid

| Layer | Location | Purpose |
| --- | --- | --- |
| **Unit Tests** | `backend/tests/unit/` | Config validation, DB client factories, scrypt password hashing, JWT tokens, RBAC guards, text chunking, document parsing, entity normalization, batch embedding caching, community detection, RRF fusion, token budget trimming, cost estimation. |
| **Integration Tests** | `backend/tests/integration/` | Full FastAPI HTTP lifecycle (`TestClient`), tenant onboarding, RBAC enforcement (`403`), SHA-256 deduplication, multi-hop retrieval, Redis query caching & corpus-version invalidation, cross-tenant isolation (`404` & zero leakage), analytics, audit logs, retention purge. |
| **Frontend & E2E Tests** | `backend/tests/e2e/` | `GraphRAGApiClient` HTTP transport + error mapping (`httpx.MockTransport`), and Streamlit `AppTest` rendering across authenticated/unauthenticated states. |

---

## 2. Exact Commands

Run all commands from the repository root (`Enterprise-GraphRAG-Engine/`):

```bash
# Run the complete pytest suite (unit + integration + frontend E2E)
.venv/bin/pytest -v

# Run only unit tests
.venv/bin/pytest backend/tests/unit -v

# Run only API integration tests
.venv/bin/pytest backend/tests/integration -v

# Run only frontend E2E tests
.venv/bin/pytest backend/tests/e2e -v

# Linting (Ruff)
.venv/bin/ruff check backend frontend scripts

# Formatting verification (Ruff)
.venv/bin/ruff format --check backend frontend scripts

# Static type checking (Mypy)
.venv/bin/mypy backend/app frontend
```

Or using `uv`:

```bash
uv run pytest -v
uv run ruff check backend frontend scripts
uv run ruff format --check backend frontend scripts
uv run mypy backend/app frontend
```

---

## 3. Load & Latency Baseline Benchmarking

With the FastAPI server running (`uvicorn` or Docker Compose) and a valid Bearer JWT:

```bash
.venv/bin/python scripts/load_benchmark.py \
  --base-url http://localhost:8000 \
  --token "<YOUR_JWT_TOKEN>" \
  --concurrency 5 \
  --requests 25
```

This reports mean, p50, p95, and p99 latency along with cache hit rate.

---

## 4. Known Testing Limitations

- Automated tests in CI run against faithful in-memory repository doubles and mocked OpenAI clients rather than live Docker PostgreSQL/Neo4j/Qdrant/Redis instances, so live database network failures or Cypher/SQL dialect edge cases should also be verified against the Docker Compose stack before production release.
- Playwright browser automation is not included; Streamlit UI flows are verified via `streamlit.testing.v1.AppTest` and `httpx.MockTransport`.
