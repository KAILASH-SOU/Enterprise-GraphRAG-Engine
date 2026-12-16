import os
import sys

backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from unittest.mock import patch

from app.core.config import Settings
from app.core.database import get_qdrant_client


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