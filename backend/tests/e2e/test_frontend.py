import sys
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIR = PROJECT_ROOT / "frontend"
if str(FRONTEND_DIR) not in sys.path:
    sys.path.insert(0, str(FRONTEND_DIR))

from api_client import ApiClientError, GraphRAGApiClient  # noqa: E402


def test_api_client_sends_bearer_token_and_maps_errors(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/api/v1/query":
            assert request.headers["Authorization"] == "Bearer test-jwt"
            return httpx.Response(
                403,
                json={
                    "error": {"code": "forbidden", "message": "Access denied.", "request_id": "1"}
                },
            )
        return httpx.Response(404, json={"error": {"code": "not_found", "message": "Missing"}})

    transport = httpx.MockTransport(handler)
    original_client = httpx.Client

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return original_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", patched_client)

    client = GraphRAGApiClient(base_url="http://api.test", token="test-jwt")
    assert client.get_health() == {"status": "ok"}

    with pytest.raises(ApiClientError) as exc_info:
        client.query(question="Test?")
    assert exc_info.value.status_code == 403
    assert "Access denied" in exc_info.value.message


def test_streamlit_home_renders_unauthenticated_and_authenticated():
    with patch("api_client.GraphRAGApiClient.get_health", return_value={"status": "ok"}):
        at = AppTest.from_file(str(FRONTEND_DIR / "streamlit_app.py"))
        at.run()
        assert not at.exception
        assert any("Enterprise GraphRAG Platform" in title.value for title in at.title)

        at.session_state["access_token"] = "jwt-token"
        at.session_state["user"] = {"email": "admin@acme.com", "role": "admin"}
        at.session_state["tenant"] = {"name": "Acme Corp", "slug": "acme-corp"}
        at.run()
        assert not at.exception
        assert any("Acme Corp" in msg.value for msg in at.success)


def test_streamlit_ask_page_renders_query_result():
    sample_result = {
        "answer": "Platform Security Team owns Zero Trust Policy.",
        "query_type": "multi_hop_relational",
        "retrieval_mode_used": "hybrid",
        "citations": [
            {
                "document_id": "doc-1",
                "document_title": "Policy.md",
                "chunk_index": 0,
                "snippet": "Zero Trust Policy is owned by Platform Security Team.",
                "score": 0.92,
                "source": "hybrid",
            }
        ],
        "graph_paths": [
            {
                "source": "Zero Trust Policy",
                "relation": "OWNED_BY",
                "target": "Platform Security Team",
                "description": "",
            }
        ],
        "communities_used": ["Cluster 1: Zero Trust Policy"],
        "usage": {
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "total_tokens": 120,
            "estimated_cost_usd": 0.000027,
            "cache_hit": False,
            "model_used": "gpt-4o-mini",
            "latency_ms": 140.0,
        },
    }

    with patch("api_client.GraphRAGApiClient.query", return_value=sample_result):
        at = AppTest.from_file(str(FRONTEND_DIR / "pages" / "1_Ask_GraphRAG.py"))
        at.session_state["access_token"] = "jwt-token"
        at.session_state["user"] = {"email": "admin@acme.com", "role": "admin"}
        at.session_state["tenant"] = {"name": "Acme Corp", "slug": "acme-corp"}
        at.session_state["last_query_result"] = sample_result
        at.run()
        assert not at.exception
        assert any("Platform Security Team owns Zero Trust Policy." in m.value for m in at.markdown)
