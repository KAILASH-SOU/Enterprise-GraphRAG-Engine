from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import load_settings
from app.core.database import get_neo4j_driver


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    driver = get_neo4j_driver(settings)

    try:
        app.state.settings = settings
        app.state.neo4j_driver = driver

        yield

    finally:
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
