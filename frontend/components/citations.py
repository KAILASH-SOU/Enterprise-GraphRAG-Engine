import streamlit as st


def _escape_dot(label: str) -> str:
    return label.replace('"', '\\"')


def render_query_result(result: dict) -> None:
    """Renders synthesized answer, usage metrics, graph paths, and citations."""
    st.markdown("### Answer")
    st.write(result.get("answer", ""))

    usage = result.get("usage", {})
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Mode", result.get("retrieval_mode_used", "-"))
    col2.metric("Query Type", result.get("query_type", "-"))
    col3.metric("Total Tokens", int(usage.get("total_tokens", 0)))
    col4.metric("Est. Cost (USD)", f"${float(usage.get('estimated_cost_usd', 0.0)):.6f}")
    col5.metric(
        "Latency",
        f"{float(usage.get('latency_ms', 0.0)):.1f} ms"
        + (" (Cached)" if usage.get("cache_hit") else ""),
    )

    communities = result.get("communities_used", [])
    if communities:
        st.caption(f"Communities consulted: {', '.join(communities)}")

    graph_paths = result.get("graph_paths", [])
    if graph_paths:
        st.markdown("### Multi-Hop Knowledge Graph Evidence")
        dot_lines = ["digraph G {", "  rankdir=LR;", "  node [shape=box, style=rounded];"]
        for path in graph_paths[:15]:
            src = _escape_dot(path["source"])
            tgt = _escape_dot(path["target"])
            rel = _escape_dot(path["relation"])
            dot_lines.append(f'  "{src}" -> "{tgt}" [label="{rel}"];')
        dot_lines.append("}")
        st.graphviz_chart("\n".join(dot_lines))
        st.dataframe(graph_paths, use_container_width=True, hide_index=True)

    citations = result.get("citations", [])
    st.markdown("### Source Citations")
    if not citations:
        st.info("No document chunk citations were needed for this response.")
        return

    for idx, cit in enumerate(citations, start=1):
        title = cit.get("document_title") or cit.get("document_id", "Document")
        label = (
            f"[{idx}] {title} — Chunk {cit['chunk_index']} "
            f"(source: {cit['source']}, score: {cit['score']})"
        )
        with st.expander(label):
            st.code(cit.get("snippet", ""), language=None)
            st.caption(f"Document ID: `{cit.get('document_id', '')}`")
