from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import load_settings
from app.core.database import get_neo4j_driver, get_qdrant_client, get_postgres_pool


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    driver = get_neo4j_driver(settings)
    qdrant_client = get_qdrant_client(settings)
    postgres_pool = await get_postgres_pool(settings)

    try:
        app.state.settings = settings
        app.state.neo4j_driver = driver
        app.state.qdrant_client = qdrant_client
        app.state.postgres_pool = postgres_pool

        yield

    finally:
        await postgres_pool.close()
        driver.close()


app = FastAPI(
	title="Enterprise GraphRAG Engine API",
	version="1.0.0",
	description="API for the Enterprise GraphRAG Engine.",
    lifespan=lifespan,
)


@app.get("/", tags=["root"])
async def root() -> dict[str, str]:
	return {"message": "Enterprise GraphRAG Engine API"}


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
	return {"status": "ok"}
