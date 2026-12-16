import os
import sys

_FRONTEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _FRONTEND_DIR not in sys.path:
    sys.path.insert(0, _FRONTEND_DIR)

import streamlit as st
from api_client import ApiClientError
from components.auth_panel import require_authenticated_client

st.set_page_config(page_title="Documents & Jobs", page_icon="📄", layout="wide")
st.title("Documents & Ingestion Jobs")
st.caption("Upload enterprise documents, inspect chunks, track background jobs, and manage retention.")

client = require_authenticated_client()
if client is None:
    st.stop()

user_role = st.session_state.get("user", {}).get("role", "viewer")

if user_role in ("admin", "editor"):
    upload_tab, paste_tab = st.tabs(["Upload File", "Paste Text"])

    with upload_tab:
        uploaded = st.file_uploader(
            "Choose a document (.txt, .md, .csv, .json, .pdf)",
            type=["txt", "md", "csv", "json", "pdf"],
        )
        if st.button("Upload and Ingest File", disabled=uploaded is None):
            if uploaded is not None:
                with st.spinner("Uploading and queuing document..."):
                    try:
                        res = client.upload_document(
                            filename=uploaded.name, content=uploaded.getvalue()
                        )
                        if res.get("deduplicated"):
                            st.info(res.get("message", "Document deduplicated."))
                        else:
                            st.success(
                                f"{res.get('message')} (Document ID: `{res.get('document_id')}`, "
                                f"Job ID: `{res.get('job_id')}`)"
                            )
                    except ApiClientError as exc:
                        st.error(exc.message)

    with paste_tab:
        with st.form("paste_doc_form"):
            title = st.text_input("Document Title", placeholder="Q4 Architecture Spec")
            source_type = st.selectbox(
                "Source Type", options=["text", "policy", "spec", "report", "wiki"]
            )
            content = st.text_area("Document Content", height=180)
            submit_text = st.form_submit_button("Ingest Text", use_container_width=True)
        if submit_text:
            with st.spinner("Submitting document..."):
                try:
                    res = client.submit_text_document(
                        title=title, content=content, source_type=source_type
                    )
                    if res.get("deduplicated"):
                        st.info(res.get("message", "Document deduplicated."))
                    else:
                        st.success(
                            f"{res.get('message')} (Document ID: `{res.get('document_id')}`, "
                            f"Job ID: `{res.get('job_id')}`)"
                        )
                except ApiClientError as exc:
                    st.error(exc.message)
else:
    st.info("You have `viewer` role. Uploading or deleting documents requires `editor` or `admin`.")

st.divider()
col_head, col_refresh, col_purge = st.columns([6, 2, 2])
with col_head:
    st.subheader("Indexed Documents")
with col_refresh:
    if st.button("Refresh Lists", use_container_width=True):
        st.rerun()
with col_purge:
    if user_role == "admin" and st.button("Purge Expired", use_container_width=True):
        with st.spinner("Running retention purge..."):
            try:
                purge_res = client.purge_expired_documents()
                st.success(f"Purged {purge_res.get('purged_count', 0)} expired documents.")
            except ApiClientError as exc:
                st.error(exc.message)

try:
    documents = client.list_documents()
    if not documents:
        st.info("No documents indexed for your organization yet.")
    else:
        st.dataframe(documents, use_container_width=True, hide_index=True)

        selected_id = st.selectbox(
            "Inspect or Delete Document",
            options=[d["id"] for d in documents],
            format_func=lambda doc_id: next(
                (f"{d['title']} ({d['status']})" for d in documents if d["id"] == doc_id),
                doc_id,
            ),
        )
        c_view, c_del = st.columns(2)
        with c_view:
            if st.button("Inspect Chunks", use_container_width=True):
                try:
                    detail = client.get_document(selected_id)
                    chunks = detail.get("chunks", [])
                    if not chunks:
                        st.info("No chunks stored yet for this document.")
                    for chunk in chunks:
                        with st.expander(
                            f"Chunk {chunk['chunk_index']} (~{chunk['token_count']} tokens)"
                        ):
                            st.write(chunk["chunk_text"])
                except ApiClientError as exc:
                    st.error(exc.message)
        with c_del:
            if user_role in ("admin", "editor") and st.button(
                "Delete Selected Document", type="secondary", use_container_width=True
            ):
                with st.spinner("Deleting document from PostgreSQL, Qdrant, and Neo4j..."):
                    try:
                        client.delete_document(selected_id)
                        st.success("Document deleted from all stores.")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)
except ApiClientError as exc:
    st.error(exc.message)

st.divider()
st.subheader("Background Ingestion Jobs")
try:
    jobs = client.list_jobs()
    if not jobs:
        st.info("No ingestion jobs recorded yet.")
    else:
        st.dataframe(jobs, use_container_width=True, hide_index=True)
except ApiClientError as exc:
    st.error(exc.message)
