# Deployment Guide

This guide covers local Docker execution, production hardening requirements, and cloud deployment preparation.

---

## 1. Local Docker Compose Execution

1. Copy the environment template and set your `OPENAI_API_KEY` and a strong `APP_SECRET_KEY`:
   ```bash
   cp .env.example .env
   ```
2. Build and start the complete 7-container stack (PostgreSQL, Neo4j, Qdrant, Redis, FastAPI backend, Celery worker, Streamlit frontend):
   ```bash
   docker compose -f infra/docker-compose.yml up --build -d
   ```
3. Inspect container health:
   ```bash
   docker compose -f infra/docker-compose.yml ps
   curl -s http://localhost:8000/health
   curl -s http://localhost:8000/ready
   ```
4. Access the applications:
   - **Streamlit UI:** `http://localhost:8501`
   - **FastAPI OpenAPI Docs:** `http://localhost:8000/docs`
   - **Neo4j Browser:** `http://localhost:7474`
   - **Qdrant Dashboard:** `http://localhost:6333/dashboard`
5. Stop the stack (add `-v` only if you want to wipe persistent volumes):
   ```bash
   docker compose -f infra/docker-compose.yml down
   ```

---

## 2. Production Configuration Checklist

- Set `APP_ENV=production` and `APP_DEBUG=false`.
- Set `APP_SECRET_KEY` to a cryptographically random value of at least 32 characters (the application rejects startup in production if missing or shorter).
- Restrict `ALLOWED_ORIGINS` to your exact HTTPS frontend domain(s).
- Never commit `.env` or secret values; inject them via your cloud secret manager.
- Use managed TLS/HTTPS termination at your load balancer or ingress.
- Scale `backend` (API) and `worker` (Celery) replicas independently based on query QPS vs. ingestion backlog.
- Back up PostgreSQL (`pg_dump`), Neo4j volumes, and Qdrant snapshots on a scheduled cadence.

---

## 3. Cloud Provider Adaptation (Provider-Neutral)

Container images are published to GitHub Container Registry via `.github/workflows/deploy.yml` (`workflow_dispatch` with manual `environment` approval).

| Component | Recommended Cloud Mapping (AWS / GCP / Azure) |
| --- | --- |
| **FastAPI Backend** | AWS ECS Fargate / Google Cloud Run / Azure Container Apps (port `8000`, `/health` & `/ready` probes) |
| **Celery Worker** | Separate container service running `celery -A app.workers.celery_app worker --loglevel=info` |
| **Streamlit Frontend** | Container service (port `8501`) with `API_BASE_URL` pointing to internal/HTTPS backend URL |
| **PostgreSQL** | Managed Postgres (RDS / Cloud SQL / Azure Flexible Server) |
| **Redis** | Managed Redis (ElastiCache / Memorystore / Azure Cache for Redis) |
| **Qdrant & Neo4j** | Qdrant Cloud / Neo4j AuraDB or dedicated persistent-disk stateful containers |

Once a cloud provider is chosen, add the provider-specific deploy step inside `.github/workflows/deploy.yml` using GitHub Environment secrets.
