import os
import sys

_FRONTEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _FRONTEND_DIR not in sys.path:
    sys.path.insert(0, _FRONTEND_DIR)

import streamlit as st
from api_client import ApiClientError
from components.auth_panel import require_authenticated_client
from components.charts import render_subgraph

st.set_page_config(page_title="Knowledge Graph", page_icon="🕸️", layout="wide")
st.title("Knowledge Graph & Communities")
st.caption("Explore tenant-isolated entities, relationships, and precomputed graph communities.")

client = require_authenticated_client()
if client is None:
    st.stop()

user_role = st.session_state.get("user", {}).get("role", "viewer")

col_search, col_rebuild = st.columns([4, 2])
with col_search:
    entity_filter = st.text_input(
        "Filter entities or subgraph", placeholder="Leave blank to view top graph slice"
    )
with col_rebuild:
    st.write("")
    st.write("")
    if user_role in ("admin", "editor"):
        if st.button("Rebuild Communities", use_container_width=True):
            with st.spinner("Detecting communities and generating summaries..."):
                try:
                    res = client.rebuild_communities()
                    st.success(f"Built {res.get('community_count', 0)} communities.")
                except ApiClientError as exc:
                    st.error(exc.message)

graph_tab, entities_tab, communities_tab = st.tabs(
    ["Subgraph Explorer", "Entities", "Community Summaries"]
)

with graph_tab:
    try:
        subgraph = client.get_subgraph(entity=entity_filter, limit=40)
        render_subgraph(subgraph.get("nodes", []), subgraph.get("edges", []))
    except ApiClientError as exc:
        st.error(exc.message)

with entities_tab:
    try:
        entities = client.list_entities(search=entity_filter, limit=100)
        if not entities:
            st.info("No entities found for your tenant.")
        else:
            st.dataframe(entities, use_container_width=True, hide_index=True)
    except ApiClientError as exc:
        st.error(exc.message)

with communities_tab:
    try:
        communities = client.list_communities()
        if not communities:
            st.info("No communities generated yet. Click 'Rebuild Communities' after ingesting documents.")
        else:
            for comm in communities:
                with st.expander(f"{comm['title']} ({comm['entity_count']} entities)"):
                    st.write(comm["summary"])
    except ApiClientError as exc:
        st.error(exc.message)
