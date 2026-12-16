import asyncio
import os
import sys

backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from unittest.mock import AsyncMock  # noqa: E402

from app.pipeline.embeddings import get_embedding  # noqa: E402


async def test_get_embedding_happy_path():
    mock_client = AsyncMock()
    mock_client.embeddings.create = AsyncMock()

    mock_embedding = type("Embedding", (), {"embedding": [0.1, 0.2, 0.3]})()
    mock_client.embeddings.create.return_value.data = [mock_embedding]

    result = await get_embedding("hello world", mock_client, model="text-embedding-3-small")

    assert result == [0.1, 0.2, 0.3]
    mock_client.embeddings.create.assert_called_once_with(
        input="hello world",
        model="text-embedding-3-small",
    )


if __name__ == "__main__":
    asyncio.run(test_get_embedding_happy_path())
    print("TEST PASSED")
