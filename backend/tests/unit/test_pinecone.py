import os
import sys
from unittest.mock import MagicMock, patch

import pytest

backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.config import Settings, load_settings  # noqa: E402
from app.core.database import get_pinecone_client, get_vector_client  # noqa: E402
from app.db.migrations import ensure_pinecone_index  # noqa: E402
from app.repositories.vector_repo import (  # noqa: E402
    PineconeVectorRepository,
    VectorRepository,
    build_pinecone_vector_id,
    create_vector_repository,
)


def test_load_settings_auto_selects_pinecone_when_api_key_present(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "bolt://localhost:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "password")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("VECTOR_BACKEND", raising=False)
    monkeypatch.setenv("PINECONE_API_KEY", "pcsk-test-key")
    monkeypatch.setenv("PINECONE_INDEX_NAME", "my-index")

    settings = load_settings()

    assert settings.vector_backend == "pinecone"
    assert settings.pinecone_api_key == "pcsk-test-key"
    assert settings.pinecone_index_name == "my-index"
    assert settings.pinecone_cloud == "aws"
    assert settings.pinecone_region == "us-east-1"


def test_load_settings_pinecone_requires_api_key(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "bolt://localhost:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "password")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("VECTOR_BACKEND", "pinecone")
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)

    with pytest.raises(ValueError, match="PINECONE_API_KEY"):
        load_settings()


def test_get_pinecone_client_and_dispatch():
    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        vector_backend="pinecone",
        pinecone_api_key="pcsk-secret",
    )

    with patch("app.core.database.Pinecone") as mock_pc:
        get_pinecone_client(settings)
        mock_pc.assert_called_once_with(api_key="pcsk-secret")

    with patch("app.core.database.Pinecone") as mock_pc:
        get_vector_client(settings)
        mock_pc.assert_called_once_with(api_key="pcsk-secret")


def test_create_vector_repository_switches_by_backend():
    mock_client = MagicMock()
    pinecone_settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        vector_backend="pinecone",
        pinecone_api_key="pcsk-secret",
        pinecone_index_name="graphrag-embeddings",
    )
    qdrant_settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        vector_backend="qdrant",
    )

    assert isinstance(
        create_vector_repository(mock_client, pinecone_settings), PineconeVectorRepository
    )
    assert isinstance(create_vector_repository(mock_client, qdrant_settings), VectorRepository)


def test_pinecone_upsert_search_and_tenant_isolation():
    mock_index = MagicMock()
    mock_client = MagicMock()
    mock_client.Index.return_value = mock_index

    repo = PineconeVectorRepository(mock_client, "graphrag-embeddings")
    count = repo.upsert_document_chunks(
        tenant_id="tenant-a",
        document_id="doc-1",
        document_title="Security Policy",
        chunks=[(0, "Chunk zero text", [0.1, 0.2]), (1, "Chunk one text", [0.3, 0.4])],
    )

    assert count == 2
    mock_client.Index.assert_called_once_with("graphrag-embeddings")
    mock_index.upsert.assert_called_once()
    upsert_kwargs = mock_index.upsert.call_args.kwargs
    assert upsert_kwargs["namespace"] == "tenant-a"
    assert upsert_kwargs["vectors"][0]["id"] == build_pinecone_vector_id("doc-1", 0)
    assert upsert_kwargs["vectors"][0]["metadata"]["tenant_id"] == "tenant-a"

    mock_index.query.return_value = {
        "matches": [
            {
                "id": "doc-1#0",
                "score": 0.92,
                "metadata": {
                    "tenant_id": "tenant-a",
                    "document_id": "doc-1",
                    "document_title": "Security Policy",
                    "chunk_index": 0,
                    "chunk_text": "Chunk zero text",
                },
            },
            {
                "id": "doc-2#0",
                "score": 0.99,
                "metadata": {
                    "tenant_id": "tenant-b",
                    "document_id": "doc-2",
                    "document_title": "Other Tenant Doc",
                    "chunk_index": 0,
                    "chunk_text": "Must be filtered out",
                },
            },
        ]
    }

    hits = repo.search_similar(
        tenant_id="tenant-a",
        query_vector=[0.1, 0.2],
        limit=5,
        document_ids=["doc-1"],
    )

    query_kwargs = mock_index.query.call_args.kwargs
    assert query_kwargs["namespace"] == "tenant-a"
    assert query_kwargs["filter"] == {
        "tenant_id": {"$eq": "tenant-a"},
        "document_id": {"$in": ["doc-1"]},
    }
    assert len(hits) == 1
    assert hits[0]["document_id"] == "doc-1"
    assert hits[0]["score"] == 0.92


def test_pinecone_delete_with_prefix_fallback():
    mock_index = MagicMock()
    mock_index.delete.side_effect = [RuntimeError("filter delete unsupported"), None]
    mock_index.list.return_value = [["doc-1#0", "doc-1#1"]]

    mock_client = MagicMock()
    mock_client.Index.return_value = mock_index

    repo = PineconeVectorRepository(mock_client, "graphrag-embeddings", host="https://idx.pinecone.io")
    repo.delete_document_vectors(tenant_id="tenant-a", document_id="doc-1")

    mock_client.Index.assert_called_once_with(host="https://idx.pinecone.io")
    mock_index.list.assert_called_once_with(prefix="doc-1#", namespace="tenant-a")
    assert mock_index.delete.call_count == 2
    assert mock_index.delete.call_args_list[1].kwargs == {
        "ids": ["doc-1#0", "doc-1#1"],
        "namespace": "tenant-a",
    }


def test_ensure_pinecone_index_creates_serverless_when_missing(monkeypatch):
    mock_pinecone_mod = MagicMock()
    mock_pinecone_mod.ServerlessSpec = lambda cloud, region: {"cloud": cloud, "region": region}
    monkeypatch.setitem(sys.modules, "pinecone", mock_pinecone_mod)

    mock_client = MagicMock()
    mock_client.has_index.return_value = False

    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
        vector_backend="pinecone",
        pinecone_api_key="pcsk-secret",
        pinecone_index_name="graphrag-embeddings",
        pinecone_cloud="aws",
        pinecone_region="us-east-1",
        embedding_dimension=3072,
    )

    ensure_pinecone_index(mock_client, settings)

    mock_client.create_index.assert_called_once_with(
        name="graphrag-embeddings",
        dimension=3072,
        metric="cosine",
        spec={"cloud": "aws", "region": "us-east-1"},
    )


def test_load_settings_groq_with_pinecone_inference_defaults(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "bolt://localhost:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "password")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_COMPLEX_MODEL", raising=False)
    monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
    monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("EMBEDDING_DIMENSION", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_groq_key")
    monkeypatch.setenv("PINECONE_API_KEY", "pcsk_test_key")

    settings = load_settings()

    assert settings.openai_api_key == "gsk_test_groq_key"
    assert settings.openai_base_url == "https://api.groq.com/openai/v1"
    assert settings.openai_model == "llama-3.1-8b-instant"
    assert settings.openai_complex_model == "llama-3.3-70b-versatile"
    assert settings.vector_backend == "pinecone"
    assert settings.embedding_provider == "pinecone"
    assert settings.openai_embedding_model == "llama-text-embed-v2"
    assert settings.embedding_dimension == 1024


async def test_pinecone_inference_embeddings_single_and_batch():
    from app.pipeline.embeddings import get_embedding, get_embeddings_batch

    mock_pc = MagicMock()
    mock_pc.inference.embed.side_effect = [
        {"data": [{"values": [0.5, 0.25]}]},
        {"data": [{"values": [0.1, 0.2]}, {"values": [0.3, 0.4]}]},
    ]

    single = await get_embedding(
        "What is GraphRAG?",
        client=None,
        model="llama-text-embed-v2",
        embedding_provider="pinecone",
        pinecone_client=mock_pc,
        input_type="query",
        dimension=1024,
    )
    assert single == [0.5, 0.25]
    assert mock_pc.inference.embed.call_args_list[0].kwargs == {
        "model": "llama-text-embed-v2",
        "inputs": ["What is GraphRAG?"],
        "parameters": {"input_type": "query", "truncate": "END", "dimension": 1024},
    }

    batch = await get_embeddings_batch(
        ["chunk one", "chunk two"],
        client=None,
        model="llama-text-embed-v2",
        embedding_provider="pinecone",
        pinecone_client=mock_pc,
        input_type="passage",
        dimension=1024,
    )
    assert batch == [[0.1, 0.2], [0.3, 0.4]]
    assert mock_pc.inference.embed.call_args_list[1].kwargs == {
        "model": "llama-text-embed-v2",
        "inputs": ["chunk one", "chunk two"],
        "parameters": {"input_type": "passage", "truncate": "END", "dimension": 1024},
    }
