from app.core.llm import estimate_cost_usd, estimate_tokens
from app.services.retrieval_service import (
    RetrievalService,
    classify_query,
    extract_query_terms,
    rrf_fuse,
)


def test_classify_query_modes():
    assert classify_query("Summarize the main themes across all documents") == "global_summary"
    assert (
        classify_query("Who owns the Payment API and how does it relate to PCI?")
        == "multi_hop_relational"
    )
    assert classify_query("What is the retention window for logs?") == "factual_lookup"


def test_extract_query_terms_strips_stopwords():
    terms = extract_query_terms("Which team owns the Zero Trust gateway and what does it protect?")
    assert "zero" in terms
    assert "trust" in terms
    assert "gateway" in terms
    assert "the" not in terms


def test_rrf_fuse_prioritizes_hybrid_overlap():
    vector_hits = [
        {"document_id": "d1", "document_title": "Doc 1", "chunk_index": 0, "chunk_text": "alpha"},
        {"document_id": "d2", "document_title": "Doc 2", "chunk_index": 0, "chunk_text": "beta"},
    ]
    graph_hits = [
        {"document_id": "d2", "document_title": "Doc 2", "chunk_index": 0, "chunk_text": "beta"},
    ]
    fused = rrf_fuse(vector_hits, graph_hits, top_n=2)
    assert fused[0]["document_id"] == "d2"
    assert fused[0]["source"] == "hybrid"
    assert fused[1]["document_id"] == "d1"
    assert fused[1]["source"] == "vector"


def test_context_budget_trimming_enforced():
    chunks = [
        {
            "document_id": "d1",
            "document_title": "Doc 1",
            "chunk_index": i,
            "chunk_text": "word " * 100,
        }
        for i in range(10)
    ]
    context = RetrievalService._assemble_budgeted_context(
        fused_chunks=chunks,
        graph_triples=[{"source": "A", "relation": "USES", "target": "B"}],
        communities=[{"title": "Cluster 1", "summary": "Short summary"}],
        max_tokens=180,
    )
    assert estimate_tokens(context) <= 200
    assert "[Knowledge Graph Relationships]" in context


def test_cost_estimator():
    cost = estimate_cost_usd("gpt-4o-mini", prompt_tokens=1000, completion_tokens=500)
    assert cost > 0
