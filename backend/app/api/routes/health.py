import time
from typing import Any

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse

from app.api.schemas.common import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/", response_model=dict[str, str])
async def root() -> dict[str, str]:
    return {"message": "Enterprise GraphRAG Engine API"}


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/ready", response_model=ReadinessResponse)
async def readiness_check(request: Request) -> Response:
    checks: dict[str, str] = {}
    healthy = True

    # PostgreSQL check
    try:
        pool = getattr(request.app.state, "postgres_pool", None)
        if pool is None:
            raise RuntimeError("postgres_pool missing")
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        checks["postgres"] = "ok"
    except Exception:
        checks["postgres"] = "error"
        healthy = False

    # Neo4j check
    try:
        driver = getattr(request.app.state, "neo4j_driver", None)
        if driver is None:
            raise RuntimeError("neo4j_driver missing")
        driver.verify_connectivity()
        checks["neo4j"] = "ok"
    except Exception:
        checks["neo4j"] = "error"
        healthy = False

    # Vector DB check (Pinecone or Qdrant)
    settings = getattr(request.app.state, "settings", None)
    vector_backend = getattr(settings, "vector_backend", "qdrant")
    vector_client = getattr(request.app.state, "vector_client", None) or getattr(
        request.app.state, "qdrant_client", None
    )
    if vector_backend == "pinecone":
        try:
            if vector_client is None:
                raise RuntimeError("pinecone client missing")
            pinecone_host = getattr(settings, "pinecone_host", "")
            if pinecone_host:
                vector_client.Index(host=pinecone_host).describe_index_stats()
            else:
                vector_client.list_indexes()
            checks["pinecone"] = "ok"
        except Exception:
            checks["pinecone"] = "error"
            healthy = False
    else:
        try:
            if vector_client is None:
                raise RuntimeError("qdrant_client missing")
            vector_client.get_collections()
            checks["qdrant"] = "ok"
        except Exception:
            checks["qdrant"] = "error"
            healthy = False

    # Redis check
    try:
        redis_client = getattr(request.app.state, "redis_client", None)
        if redis_client is not None:
            await redis_client.ping()
            checks["redis"] = "ok"
        else:
            checks["redis"] = "disabled"
    except Exception:
        checks["redis"] = "error"
        healthy = False

    body = ReadinessResponse(status="ready" if healthy else "degraded", checks=checks)
    return JSONResponse(
        status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=body.model_dump(),
    )


@router.get("/metrics", response_class=PlainTextResponse)
async def prometheus_metrics(request: Request) -> str:
    metrics: dict[str, Any] = getattr(request.app.state, "metrics", {})
    started_at = float(metrics.get("started_at", time.time()))
    uptime = max(0.0, time.time() - started_at)
    requests_total = int(metrics.get("requests_total", 0))
    errors_total = int(metrics.get("errors_total", 0))
    lines = [
        "# HELP graphrag_uptime_seconds Process uptime in seconds",
        "# TYPE graphrag_uptime_seconds gauge",
        f"graphrag_uptime_seconds {uptime:.2f}",
        "# HELP graphrag_http_requests_total Total HTTP requests served",
        "# TYPE graphrag_http_requests_total counter",
        f"graphrag_http_requests_total {requests_total}",
        "# HELP graphrag_http_errors_total Total HTTP 5xx responses",
        "# TYPE graphrag_http_errors_total counter",
        f"graphrag_http_errors_total {errors_total}",
    ]
    return "\n".join(lines) + "\n"
