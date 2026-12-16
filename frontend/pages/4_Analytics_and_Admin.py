import os
import sys

_FRONTEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _FRONTEND_DIR not in sys.path:
    sys.path.insert(0, _FRONTEND_DIR)

import streamlit as st
from api_client import ApiClientError
from components.auth_panel import require_authenticated_client
from components.charts import render_analytics_overview

st.set_page_config(page_title="Analytics & Admin", page_icon="📊", layout="wide")
st.title("Cost, Performance & Security Analytics")
st.caption("Monitor token consumption, cache efficiency, latency percentiles, users, and audit trails.")

client = require_authenticated_client()
if client is None:
    st.stop()

user_role = st.session_state.get("user", {}).get("role", "viewer")

try:
    summary = client.get_analytics_summary()
    render_analytics_overview(summary)
except ApiClientError as exc:
    st.error(exc.message)

st.divider()
st.subheader("Recent Query Telemetry")
try:
    queries = client.list_recent_queries(limit=25)
    if not queries:
        st.info("No queries executed yet.")
    else:
        st.dataframe(queries, use_container_width=True, hide_index=True)
except ApiClientError as exc:
    st.error(exc.message)

if user_role == "admin":
    st.divider()
    users_tab, audit_tab = st.tabs(["Tenant Users (RBAC)", "Security Audit Logs"])

    with users_tab:
        with st.form("create_user_form"):
            st.markdown("#### Invite / Create Tenant User")
            new_email = st.text_input("Email", placeholder="analyst@acme.com")
            new_password = st.text_input("Initial Password (min 8 chars)", type="password")
            new_role = st.selectbox("Role", options=["viewer", "editor", "admin"])
            submitted = st.form_submit_button("Create User")
        if submitted:
            with st.spinner("Creating user..."):
                try:
                    client.create_user(
                        email=new_email, password=new_password, role=new_role
                    )
                    st.success(f"User `{new_email}` created with role `{new_role}`.")
                    st.rerun()
                except ApiClientError as exc:
                    st.error(exc.message)

        try:
            users = client.list_users()
            st.dataframe(users, use_container_width=True, hide_index=True)
        except ApiClientError as exc:
            st.error(exc.message)

    with audit_tab:
        try:
            logs = client.list_audit_logs(limit=50)
            if not logs:
                st.info("No audit logs recorded yet.")
            else:
                st.dataframe(logs, use_container_width=True, hide_index=True)
        except ApiClientError as exc:
            st.error(exc.message)
