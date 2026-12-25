import asyncio
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import load_settings  # noqa: E402
from app.core.database import (  # noqa: E402
    get_neo4j_driver,
    get_postgres_pool,
    get_vector_client,
)
from app.db.migrations import (  # noqa: E402
    ensure_neo4j_indexes,
    ensure_vector_store,
    run_postgres_migrations,
)


async def main() -> None:
    """Initializes PostgreSQL tables, vector store (Pinecone/Qdrant), and Neo4j indexes."""
    settings = load_settings()
    pool = await get_postgres_pool(settings)
    driver = get_neo4j_driver(settings)
    vector_client = get_vector_client(settings)

    try:
        await run_postgres_migrations(pool)
        ensure_vector_store(vector_client, settings)
        ensure_neo4j_indexes(driver, settings)
        print(f"Database, {settings.vector_backend}, and Neo4j initialization completed.")
    finally:
        await pool.close()
        driver.close()


if __name__ == "__main__":
    asyncio.run(main())
