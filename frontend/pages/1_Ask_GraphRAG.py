import os
import sys

_FRONTEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _FRONTEND_DIR not in sys.path:
    sys.path.insert(0, _FRONTEND_DIR)

import streamlit as st
from api_client import ApiClientError
from components.auth_panel import require_authenticated_client
from components.citations import render_query_result

st.set_page_config(page_title="Ask GraphRAG", page_icon="💬", layout="wide")
st.title("Ask Enterprise GraphRAG")
st.caption("Hybrid semantic vector search + multi-hop knowledge graph + community summaries.")

client = require_authenticated_client()
if client is None:
    st.stop()

with st.form("ask_graphrag_form"):
    question = st.text_area(
        "Ask a question across your organization's knowledge base",
        placeholder="e.g., Which team owns the Zero Trust Policy and which services depend on it?",
        height=100,
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        retrieval_mode = st.selectbox(
            "Retrieval Mode",
            options=["auto", "hybrid", "vector", "graph", "global"],
            index=0,
        )
    with c2:
        top_k = st.slider("Top-K Evidence Chunks", min_value=1, max_value=15, value=5)
    with c3:
        use_cache = st.checkbox("Use Redis Query Cache", value=True)

    submitted = st.form_submit_button("Run GraphRAG Query", use_container_width=True)

if submitted:
    if not question.strip():
        st.warning("Please enter a question before submitting.")
    else:
        with st.spinner("Retrieving vector evidence, graph paths, and synthesizing answer..."):
            try:
                result = client.query(
                    question=question,
                    retrieval_mode=retrieval_mode,
                    top_k=int(top_k),
                    use_cache=use_cache,
                )
                st.session_state["last_query_result"] = result
            except ApiClientError as exc:
                st.error(exc.message)

last_result = st.session_state.get("last_query_result")
if last_result:
    st.divider()
    render_query_result(last_result)
else:
    st.info("Submit a question above to see grounded answers, citations, and graph paths.")
