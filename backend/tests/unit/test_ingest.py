import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.config import Settings  # noqa: E402
from app.pipeline.ingest import ingest_document  # noqa: E402


def _mock_qdrant_client_module():
    """Replace sys.modules['qdrant_client'] and ['qdrant_client.models']
    with mocks so the deferred import inside ingest_document() uses them
    instead of the real (uninstalled) package."""
    mock_qdrant_client = MagicMock()
    mock_models = MagicMock()
    mock_models.PointStruct = MagicMock()
    mock_qdrant_client.models = mock_models

    original_qdrant = sys.modules.pop("qdrant_client", None)
    original_models = sys.modules.pop("qdrant_client.models", None)

    sys.modules["qdrant_client"] = mock_qdrant_client
    sys.modules["qdrant_client.models"] = mock_models

    return (mock_qdrant_client, original_qdrant), (mock_models, original_models)


def _restore_qdrant_client_module(original_qdrant, original_models):
    if original_qdrant is not None:
        sys.modules["qdrant_client"] = original_qdrant
    else:
        sys.modules.pop("qdrant_client", None)
    if original_models is not None:
        sys.modules["qdrant_client.models"] = original_models
    else:
        sys.modules.pop("qdrant_client.models", None)


async def test_ingest_document_empty_text():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        qdrant_url="http://localhost:6333",
        qdrant_api_key="",
        qdrant_collection_name="graphrag_embeddings",
        postgres_url="postgresql://localhost:5432",
        postgres_user="postgres",
        postgres_password="postgres",
        postgres_db="graphrag",
    )

    mock_qdrant = MagicMock()
    mock_postgres_pool = AsyncMock()
    mock_neo4j_driver = MagicMock()
    mock_openai_client = AsyncMock()

    (mock_qdrant_client_module_original, mock_qdrant_models_original) = _mock_qdrant_client_module()
    try:
        result = await ingest_document(
            document_id="doc_empty",
            text="",
            settings=settings,
            qdrant_client=mock_qdrant,
            postgres_pool=mock_postgres_pool,
            neo4j_driver=mock_neo4j_driver,
            openai_client=mock_openai_client,
        )
    finally:
        _restore_qdrant_client_module(
            mock_qdrant_client_module_original, mock_qdrant_models_original
        )

    assert result == {
        "document_id": "doc_empty",
        "chunk_count": 0,
        "vectors_stored": 0,
        "graph_nodes_created": 0,
    }

    # No external calls should be made for empty text
    mock_qdrant.upsert.assert_not_called()
    mock_postgres_pool.acquire.assert_not_called()
    mock_neo4j_driver.session.assert_not_called()
    mock_openai_client.embeddings.create.assert_not_called()


async def test_ingest_document_happy_path():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        qdrant_url="http://localhost:6333",
        qdrant_api_key="",
        qdrant_collection_name="graphrag_embeddings",
        postgres_url="postgresql://localhost:5432",
        postgres_user="postgres",
        postgres_password="postgres",
        postgres_db="graphrag",
    )

    # Mock chunk_text to return 3 chunks
    mock_chunks = ["chunk one text", "chunk two text", "chunk three text"]

    # Mock get_embedding to return a fixed embedding vector
    mock_embedding = [0.1, 0.2, 0.3]

    # Mock Qdrant client
    mock_qdrant = MagicMock()

    # Mock PostgreSQL pool
    mock_conn = AsyncMock()
    mock_acquire_ctx = AsyncMock()
    mock_acquire_ctx.__aenter__.return_value = mock_conn
    mock_acquire_ctx.__aexit__.return_value = AsyncMock(return_value=False)
    mock_postgres_pool = MagicMock()
    mock_postgres_pool.acquire = MagicMock(return_value=mock_acquire_ctx)

    # Mock Neo4j driver
    mock_session = MagicMock()
    mock_neo4j_driver = MagicMock()
    mock_neo4j_driver.session.return_value.__enter__.return_value = mock_session

    # Mock OpenAI client
    mock_openai_client = AsyncMock()
    mock_openai_client.embeddings.create = AsyncMock()
    mock_embedding_obj = MagicMock()
    mock_embedding_obj.embedding = mock_embedding
    mock_openai_client.embeddings.create.return_value.data = [mock_embedding_obj]

    (mock_qdrant_client_module_original, mock_qdrant_models_original) = _mock_qdrant_client_module()
    try:
        with patch("app.pipeline.ingest.chunk_text", return_value=mock_chunks):
            result = await ingest_document(
                document_id="doc_123",
                text="This is a test document with multiple chunks for ingestion.",
                settings=settings,
                qdrant_client=mock_qdrant,
                postgres_pool=mock_postgres_pool,
                neo4j_driver=mock_neo4j_driver,
                openai_client=mock_openai_client,
            )
    finally:
        _restore_qdrant_client_module(
            mock_qdrant_client_module_original, mock_qdrant_models_original
        )

    # Verify return value
    assert result == {
        "document_id": "doc_123",
        "chunk_count": 3,
        "vectors_stored": 3,
        "graph_nodes_created": 4,  # 3 chunks + 1 document node
    }

    # Verify Qdrant upsert was called with 3 points
    mock_qdrant.upsert.assert_called_once()
    upsert_call = mock_qdrant.upsert.call_args
    assert upsert_call.kwargs["collection_name"] == "graphrag_embeddings"
    assert len(upsert_call.kwargs["points"]) == 3

    # Verify PostgreSQL inserts were called 3 times
    assert mock_conn.execute.call_count == 3

    # Verify Neo4j session was used
    mock_neo4j_driver.session.assert_called_once_with(database="neo4j")

    # Verify OpenAI embeddings.create was called 3 times
    assert mock_openai_client.embeddings.create.call_count == 3


if __name__ == "__main__":
    asyncio.run(test_ingest_document_empty_text())
    asyncio.run(test_ingest_document_happy_path())
    print("ALL INGEST TESTS PASSED")
