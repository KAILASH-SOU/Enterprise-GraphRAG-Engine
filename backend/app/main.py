import os
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import analytics, auth, documents, graph, health, query
from app.core.config import load_settings
from app.core.database import (
    get_neo4j_driver,
    get_postgres_pool,
    get_redis_client,
    get_vector_client,
)
from app.core.exceptions import register_exception_handlers
from app.core.llm import get_openai_client
from app.core.logging import configure_logging, get_logger, request_id_var
from app.db.migrations import (
    ensure_neo4j_indexes,
    ensure_vector_store,
    run_postgres_migrations,
)
from app.workers.tasks import dispatch_ingestion_task

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    configure_logging(settings.log_level)

    driver = get_neo4j_driver(settings)
    vector_client = get_vector_client(settings)
    postgres_pool = await get_postgres_pool(settings)
    redis_client = get_redis_client(settings)
    openai_client = get_openai_client(settings)

    await run_postgres_migrations(postgres_pool)
    try:
        ensure_vector_store(vector_client, settings)
    except Exception as exc:
        logger.warning(
            "Vector store initialization deferred",
            extra={"extra_data": {"backend": settings.vector_backend, "error": str(exc)}},
        )
    try:
        ensure_neo4j_indexes(driver, settings)
    except Exception as exc:
        logger.warning(
            "Neo4j index initialization deferred",
            extra={"extra_data": {"error": str(exc)}},
        )

    try:
        app.state.settings = settings
        app.state.neo4j_driver = driver
        app.state.vector_client = vector_client
        app.state.qdrant_client = vector_client if settings.vector_backend == "qdrant" else None
        app.state.postgres_pool = postgres_pool
        app.state.redis_client = redis_client
        app.state.openai_client = openai_client
        app.state.task_dispatcher = dispatch_ingestion_task
        app.state.metrics = {
            "started_at": time.time(),
            "requests_total": 0,
            "errors_total": 0,
        }
        yield
    finally:
        await redis_client.aclose()
        await postgres_pool.close()
        driver.close()


def create_app(*, custom_lifespan: Any = None) -> FastAPI:
    """Builds and configures the FastAPI application instance."""
    application = FastAPI(
        title="Enterprise GraphRAG Engine API",
        version="1.0.0",
        description="Enterprise-grade multi-tenant distributed GraphRAG platform.",
        lifespan=custom_lifespan or lifespan,
    )

    register_exception_handlers(application)

    origins_env = os.environ.get("ALLOWED_ORIGINS", "http://localhost:8501,http://127.0.0.1:8501")
    allowed_origins = [origin.strip() for origin in origins_env.split(",") if origin.strip()]

    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next: Any) -> Response:
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        token = request_id_var.set(req_id)
        started = time.perf_counter()
        metrics = getattr(application.state, "metrics", None)
        if isinstance(metrics, dict):
            metrics["requests_total"] = int(metrics.get("requests_total", 0)) + 1

        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        if isinstance(metrics, dict) and response.status_code >= 500:
            metrics["errors_total"] = int(metrics.get("errors_total", 0)) + 1

        response.headers["X-Request-ID"] = req_id
        logger.info(
            "HTTP request completed",
            extra={
                "extra_data": {
                    "method": request.method,
                    "path": str(request.url.path),
                    "status_code": response.status_code,
                    "latency_ms": elapsed_ms,
                }
            },
        )
        return response

    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(documents.router)
    application.include_router(query.router)
    application.include_router(graph.router)
    application.include_router(analytics.router)

    return application


app = create_app()
