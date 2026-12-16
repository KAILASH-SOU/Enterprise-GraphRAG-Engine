import streamlit as st


def render_analytics_overview(summary: dict) -> None:
    """Renders top-level cost, cache, document, and latency KPI cards."""
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Documents Indexed", int(summary.get("total_documents", 0)))
    c2.metric("Total Chunks", int(summary.get("total_chunks", 0)))
    c3.metric("Total Queries", int(summary.get("total_queries", 0)))
    c4.metric("Cache Hit Rate", f"{float(summary.get('cache_hit_rate', 0.0)) * 100:.1f}%")

    c5, c6, c7, c8 = st.columns(4)
    c5.metric("Total Tokens", f"{int(summary.get('total_tokens', 0)):,}")
    c6.metric("Total LLM Cost", f"${float(summary.get('total_cost_usd', 0.0)):.6f}")
    c7.metric("Est. Cache Savings", f"${float(summary.get('estimated_savings_usd', 0.0)):.6f}")
    p50 = float(summary.get("p50_latency_ms", 0.0))
    p95 = float(summary.get("p95_latency_ms", 0.0))
    c8.metric("Latency (p50 / p95)", f"{p50:.1f} / {p95:.1f} ms")


def render_subgraph(nodes: list[dict], edges: list[dict]) -> None:
    """Renders a tenant knowledge graph slice using Graphviz."""
    if not edges and not nodes:
        st.info("No graph nodes or relationships match your current filter.")
        return

    dot_lines = [
        "digraph KnowledgeGraph {",
        "  rankdir=LR;",
        '  node [shape=ellipse, style=filled, fillcolor="#eef4ff"];',
    ]
    for node in nodes:
        name = str(node["name"]).replace('"', '\\"')
        etype = str(node.get("entity_type", "CONCEPT")).replace('"', '\\"')
        dot_lines.append(f'  "{name}" [label="{name}\\n({etype})"];')
    for edge in edges:
        src = str(edge["source"]).replace('"', '\\"')
        tgt = str(edge["target"]).replace('"', '\\"')
        rel = str(edge["relation"]).replace('"', '\\"')
        dot_lines.append(f'  "{src}" -> "{tgt}" [label="{rel}"];')
    dot_lines.append("}")
    st.graphviz_chart("\n".join(dot_lines))
