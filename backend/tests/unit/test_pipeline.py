import json
from unittest.mock import AsyncMock

import pytest
from app.core.exceptions import ValidationError
from app.pipeline.community import detect_communities, summarize_communities
from app.pipeline.embeddings import get_embeddings_batch
from app.pipeline.extractor import (
    extract_entities_and_relationships,
    normalize_entity_name,
    normalize_relation_type,
)
from app.pipeline.parser import compute_content_hash, extract_text_from_upload


def test_compute_content_hash_normalizes_whitespace():
    assert compute_content_hash("Hello   world\n!") == compute_content_hash("Hello world !")


def test_extract_text_from_upload_formats():
    text, stype = extract_text_from_upload("notes.md", b"# Heading\nBody text")
    assert stype == "markdown"
    assert "Heading" in text

    json_text, jtype = extract_text_from_upload("config.json", b'{"service":"auth"}')
    assert jtype == "json"
    assert '"service": "auth"' in json_text

    csv_text, ctype = extract_text_from_upload("teams.csv", b"team,owner\nSec,Alice")
    assert ctype == "csv"
    assert "Sec | Alice" in csv_text


def test_extract_text_from_upload_rejects_unsupported():
    with pytest.raises(ValidationError):
        extract_text_from_upload("malware.exe", b"binary")


def test_entity_and_relation_normalization():
    assert normalize_entity_name("  Zero   Trust Policy ") == "zero trust policy"
    assert normalize_relation_type("owned by") == "OWNED_BY"


async def test_extract_entities_and_relationships_parses_and_deduplicates():
    payload = {
        "entities": [
            {"name": "Zero Trust Policy", "type": "POLICY", "description": "Core rule"},
            {"name": "zero  trust policy", "type": "POLICY", "description": "Duplicate"},
            {"name": "Security Team", "type": "TEAM", "description": "Owners"},
        ],
        "relationships": [
            {
                "source": "Zero Trust Policy",
                "target": "Security Team",
                "relation": "owned by",
                "description": "Governance",
            },
            {
                "source": "zero trust policy",
                "target": "Security Team",
                "relation": "OWNED_BY",
                "description": "Duplicate edge",
            },
        ],
    }
    mock_client = AsyncMock()
    mock_msg = type("Msg", (), {"content": json.dumps(payload)})()
    mock_choice = type("Choice", (), {"message": mock_msg})()
    mock_client.chat.completions.create.return_value = type(
        "Resp", (), {"choices": [mock_choice]}
    )()

    entities, relationships = await extract_entities_and_relationships("text", mock_client)
    assert len(entities) == 2
    assert len(relationships) == 1
    assert relationships[0].relation_type == "OWNED_BY"


async def test_get_embeddings_batch_uses_cache_and_batches():
    class FakeCache:
        def __init__(self):
            self.store = {}

        async def get_cached_embedding(self, model, text):
            return self.store.get((model, text))

        async def set_cached_embedding(self, model, text, vec):
            self.store[(model, text)] = vec

    cache = FakeCache()
    cache.store[("text-embedding-3-small", "cached chunk")] = [0.9, 0.9]

    mock_client = AsyncMock()
    emb_item = type("Emb", (), {"embedding": [0.1, 0.2]})()
    mock_client.embeddings.create.return_value = type("Resp", (), {"data": [emb_item]})()

    vectors = await get_embeddings_batch(
        ["cached chunk", "fresh chunk"],
        mock_client,
        model="text-embedding-3-small",
        cache_repo=cache,
    )
    assert vectors == [[0.9, 0.9], [0.1, 0.2]]
    mock_client.embeddings.create.assert_called_once_with(
        input=["fresh chunk"],
        model="text-embedding-3-small",
    )


async def test_community_detection_and_summarization():
    nodes = [
        {"canonical_name": "a", "name": "Service A", "entity_type": "SERVICE", "description": ""},
        {"canonical_name": "b", "name": "Team B", "entity_type": "TEAM", "description": ""},
        {"canonical_name": "c", "name": "Policy C", "entity_type": "POLICY", "description": ""},
    ]
    edges = [
        {"source": "a", "target": "b", "relation_type": "OWNED_BY"},
        {"source": "b", "target": "c", "relation_type": "ENFORCES"},
    ]
    clusters = detect_communities(nodes, edges)
    assert len(clusters) == 1
    assert clusters[0]["entity_count"] == 3

    summarized = await summarize_communities(clusters, openai_client=None)
    assert len(summarized) == 1
    assert "Service A" in summarized[0]["summary"]
