import asyncio
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import load_settings  # noqa: E402
from app.core.database import get_neo4j_driver, get_postgres_pool, get_qdrant_client  # noqa: E402
from app.db.migrations import (  # noqa: E402
    ensure_neo4j_indexes,
    ensure_qdrant_collection,
    run_postgres_migrations,
)


async def main() -> None:
    """Initializes PostgreSQL tables, Qdrant collection/indexes, and Neo4j indexes."""
    settings = load_settings()
    pool = await get_postgres_pool(settings)
    driver = get_neo4j_driver(settings)
    qdrant = get_qdrant_client(settings)

    try:
        await run_postgres_migrations(pool)
        ensure_qdrant_collection(qdrant, settings)
        ensure_neo4j_indexes(driver, settings)
        print("Database, Qdrant, and Neo4j initialization completed.")
    finally:
        await pool.close()
        driver.close()


if __name__ == "__main__":
    asyncio.run(main())
