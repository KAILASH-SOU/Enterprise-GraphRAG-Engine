import streamlit as st
from api_client import ApiClientError, GraphRAGApiClient


def _save_session(auth_payload: dict) -> None:
    st.session_state["access_token"] = auth_payload["access_token"]
    st.session_state["user"] = auth_payload["user"]
    st.session_state["tenant"] = auth_payload["tenant"]


def clear_session() -> None:
    for key in ("access_token", "user", "tenant", "last_query_result"):
        st.session_state.pop(key, None)


def render_sidebar_session() -> None:
    user = st.session_state.get("user")
    tenant = st.session_state.get("tenant")
    if user and tenant:
        with st.sidebar:
            st.markdown("### Workspace")
            st.write(f"**Organization:** {tenant['name']} (`{tenant['slug']}`)")
            st.write(f"**User:** {user['email']}")
            st.write(f"**Role:** `{user['role']}`")
            if st.button("Sign out", use_container_width=True):
                clear_session()
                st.rerun()


def render_auth_forms() -> None:
    st.subheader("Sign in or Register Organization")
    login_tab, register_tab = st.tabs(["Sign In", "Create Tenant Workspace"])

    with login_tab:
        with st.form("login_form"):
            tenant_slug = st.text_input("Organization Slug", placeholder="acme-corp")
            email = st.text_input("Email", placeholder="admin@acme.com")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign In", use_container_width=True)
        if submitted:
            client = GraphRAGApiClient()
            with st.spinner("Authenticating..."):
                try:
                    payload = client.login(
                        tenant_slug=tenant_slug, email=email, password=password
                    )
                    _save_session(payload)
                    st.success("Signed in successfully.")
                    st.rerun()
                except ApiClientError as exc:
                    st.error(exc.message)

    with register_tab:
        with st.form("register_form"):
            tenant_name = st.text_input("Organization Name", placeholder="Acme Corp")
            tenant_slug = st.text_input("Organization Slug", placeholder="acme-corp")
            email = st.text_input("Admin Email", placeholder="admin@acme.com")
            password = st.text_input("Password (min 8 chars)", type="password")
            retention_days = st.number_input(
                "Document Retention (days)", min_value=1, max_value=3650, value=365
            )
            submitted = st.form_submit_button("Create Workspace", use_container_width=True)
        if submitted:
            client = GraphRAGApiClient()
            with st.spinner("Creating tenant workspace..."):
                try:
                    payload = client.register_tenant(
                        tenant_name=tenant_name,
                        tenant_slug=tenant_slug,
                        email=email,
                        password=password,
                        retention_days=int(retention_days),
                    )
                    _save_session(payload)
                    st.success("Organization registered and signed in as admin.")
                    st.rerun()
                except ApiClientError as exc:
                    st.error(exc.message)


def require_authenticated_client() -> GraphRAGApiClient | None:
    """Renders sidebar session info or login gate, returning an authenticated API client."""
    token = st.session_state.get("access_token")
    if not token:
        st.warning("Please sign in to access your organization's GraphRAG workspace.")
        render_auth_forms()
        return None
    render_sidebar_session()
    return GraphRAGApiClient(token=token)
