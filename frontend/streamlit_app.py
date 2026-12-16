import os
import sys

_FRONTEND_DIR = os.path.dirname(os.path.abspath(__file__))
if _FRONTEND_DIR not in sys.path:
    sys.path.insert(0, _FRONTEND_DIR)

import streamlit as st
from api_client import ApiClientError, GraphRAGApiClient
from components.auth_panel import render_auth_forms, render_sidebar_session

st.set_page_config(
    page_title="Enterprise GraphRAG Platform",
    page_icon="🕸️",
    layout="wide",
)

st.title("Enterprise GraphRAG Platform")
st.caption(
    "Multi-tenant, cost-optimized hybrid Graph + Vector knowledge retrieval and reasoning."
)

# Backend status check
with st.sidebar:
    st.markdown("### Platform Status")
    probe_client = GraphRAGApiClient()
    try:
        health = probe_client.get_health()
        st.success(f"API: {health.get('status', 'ok').upper()}")
    except ApiClientError as exc:
        st.error(f"API unreachable: {exc.message}")

token = st.session_state.get("access_token")
if not token:
    render_auth_forms()
else:
    render_sidebar_session()
    user = st.session_state.get("user", {})
    tenant = st.session_state.get("tenant", {})

    st.success(
        f"Connected to **{tenant.get('name', '')}** (`{tenant.get('slug', '')}`) "
        f"as `{user.get('email', '')}` (`{user.get('role', '')}`)."
    )

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown("#### 1. Ask GraphRAG")
        st.write("Query enterprise knowledge with multi-hop Neo4j + Qdrant hybrid retrieval.")
    with col2:
        st.markdown("#### 2. Documents & Jobs")
        st.write("Upload files or text, deduplicate content, and monitor Celery ingestion jobs.")
    with col3:
        st.markdown("#### 3. Knowledge Graph")
        st.write("Explore extracted entities, relationships, and community summaries.")
    with col4:
        st.markdown("#### 4. Analytics & Admin")
        st.write("Track token cost, cache savings, latency, RBAC users, and audit logs.")

    st.info("Use the navigation menu in the left sidebar to switch between workspace modules.")
