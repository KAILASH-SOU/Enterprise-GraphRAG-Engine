import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.config import Settings  # noqa: E402
from app.core.database import get_postgres_pool, get_qdrant_client  # noqa: E402


def test_get_qdrant_client_init():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        qdrant_url="http://localhost:6333",
        qdrant_api_key="",
        qdrant_collection_name="graphrag_embeddings",
    )

    with patch("app.core.database.QdrantClient") as mock_qdrant:
        get_qdrant_client(settings)

        mock_qdrant.assert_called_once_with(
            url="http://localhost:6333",
            api_key=None,
        )


def test_get_qdrant_client_init_with_api_key():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        qdrant_url="http://localhost:6333",
        qdrant_api_key="my-secret-api-key",
        qdrant_collection_name="graphrag_embeddings",
    )

    with patch("app.core.database.QdrantClient") as mock_qdrant:
        get_qdrant_client(settings)

        mock_qdrant.assert_called_once_with(
            url="http://localhost:6333",
            api_key="my-secret-api-key",
        )


def test_get_qdrant_client_in_memory():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        qdrant_url=":memory:",
    )

    with patch("app.core.database.QdrantClient") as mock_qdrant:
        get_qdrant_client(settings)

        mock_qdrant.assert_called_once_with(":memory:")


def test_get_qdrant_client_local_path():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        qdrant_url="local:///tmp/qdrant_data",
    )

    with patch("app.core.database.QdrantClient") as mock_qdrant:
        get_qdrant_client(settings)

        mock_qdrant.assert_called_once_with(path="/tmp/qdrant_data")


def _mock_asyncpg_module():
    """Replace sys.modules['asyncpg'] with a mock so the deferred import
    inside get_postgres_pool() uses it instead of the real (uninstalled) package."""
    mock_asyncpg = MagicMock()
    mock_asyncpg.create_pool = AsyncMock()
    original = sys.modules.pop("asyncpg", None)
    sys.modules["asyncpg"] = mock_asyncpg
    return mock_asyncpg, original


def _restore_asyncpg_module(original):
    if original is not None:
        sys.modules["asyncpg"] = original
    else:
        sys.modules.pop("asyncpg", None)


async def test_get_postgres_pool_init():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        postgres_url="postgresql://localhost:5432",
        postgres_user="postgres",
        postgres_password="postgres",
        postgres_db="graphrag",
    )

    mock_asyncpg, original = _mock_asyncpg_module()
    try:
        await get_postgres_pool(settings)

        mock_asyncpg.create_pool.assert_called_once_with(
            host="localhost",
            port=5432,
            user="postgres",
            password="postgres",
            database="graphrag",
        )
    finally:
        _restore_asyncpg_module(original)


async def test_get_postgres_pool_init_no_password():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        postgres_url="postgresql://localhost:5432",
        postgres_user="postgres",
        postgres_password="",
        postgres_db="graphrag",
    )

    mock_asyncpg, original = _mock_asyncpg_module()
    try:
        await get_postgres_pool(settings)

        mock_asyncpg.create_pool.assert_called_once_with(
            host="localhost",
            port=5432,
            user="postgres",
            password=None,
            database="graphrag",
        )
    finally:
        _restore_asyncpg_module(original)


async def test_get_postgres_pool_init_custom_port():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        postgres_url="postgresql://db.example.com:5433",
        postgres_user="app_user",
        postgres_password="app_pass",
        postgres_db="app_db",
    )

    mock_asyncpg, original = _mock_asyncpg_module()
    try:
        await get_postgres_pool(settings)

        mock_asyncpg.create_pool.assert_called_once_with(
            host="db.example.com",
            port=5433,
            user="app_user",
            password="app_pass",
            database="app_db",
        )
    finally:
        _restore_asyncpg_module(original)


async def test_get_postgres_pool_init_with_sslmode_setting():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        postgres_url="postgresql://ep-cool-host.neon.tech:5432",
        postgres_user="neon_user",
        postgres_password="neon_password",
        postgres_db="neondb",
        postgres_sslmode="require",
    )

    mock_asyncpg, original = _mock_asyncpg_module()
    try:
        await get_postgres_pool(settings)

        mock_asyncpg.create_pool.assert_called_once_with(
            host="ep-cool-host.neon.tech",
            port=5432,
            user="neon_user",
            password="neon_password",
            database="neondb",
            ssl="require",
        )
    finally:
        _restore_asyncpg_module(original)


async def test_get_postgres_pool_init_with_sslmode_query_param():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        postgres_url="postgresql://ep-cool-host.neon.tech:5432/neondb?sslmode=require",
        postgres_user="neon_user",
        postgres_password="neon_password",
        postgres_db="neondb",
    )

    mock_asyncpg, original = _mock_asyncpg_module()
    try:
        await get_postgres_pool(settings)

        mock_asyncpg.create_pool.assert_called_once_with(
            host="ep-cool-host.neon.tech",
            port=5432,
            user="neon_user",
            password="neon_password",
            database="neondb",
            ssl="require",
        )
    finally:
        _restore_asyncpg_module(original)


async def test_get_postgres_pool_invalid_sslmode():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        postgres_url="postgresql://localhost:5432",
        postgres_sslmode="invalid-mode",
    )

    mock_asyncpg, original = _mock_asyncpg_module()
    try:
        try:
            await get_postgres_pool(settings)
            assert False, "Expected ValueError for unsupported POSTGRES_SSLMODE"
        except ValueError as exc:
            assert "POSTGRES_SSLMODE" in str(exc)
    finally:
        _restore_asyncpg_module(original)


if __name__ == "__main__":
    asyncio.run(test_get_postgres_pool_init())
    asyncio.run(test_get_postgres_pool_init_no_password())
    asyncio.run(test_get_postgres_pool_init_custom_port())
    asyncio.run(test_get_postgres_pool_init_with_sslmode_setting())
    asyncio.run(test_get_postgres_pool_init_with_sslmode_query_param())
    asyncio.run(test_get_postgres_pool_invalid_sslmode())
    print("ALL POSTGRES TESTS PASSED")
