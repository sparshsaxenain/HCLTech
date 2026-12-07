import streamlit as st
import requests
from ui import BASE_URL, setup_page, check_response

user, headers = setup_page("Document Ingestion", "📁", ["admin"])

st.title("Document Ingestion")
st.write("Upload and index policy documents for evidence-based retrieval.")

with st.form("ingestion_form"):
    uploaded_file = st.file_uploader("Policy document", type=["pdf", "docx", "txt"])
    title = st.text_input("Document title")
    policy_id = st.text_input("Policy ID")
    organization = st.text_input("Organization", value="default")
    version = st.text_input("Version", value="unknown")
    effective_date = st.date_input("Effective date", value=None)
    approval_status = st.selectbox(
        "Approval status", ["unknown", "approved", "draft", "superseded"]
    )
    visibility = st.selectbox("Document Visibility", ["internal", "restricted"])
    st.caption("Internal: all authenticated roles. Restricted: admins and auditors only.")
    submitted = st.form_submit_button("Upload and Index")

if submitted:
    if uploaded_file is None or not title.strip() or not policy_id.strip():
        st.error("Select a file and enter a document title and policy ID.")
    else:
        files = {
            "file": (
                uploaded_file.name,
                uploaded_file.getvalue(),
                uploaded_file.type,
            )
        }
        data = {
            "title": title.strip(),
            "policy_id": policy_id.strip(),
            "organization": organization.strip(),
            "version": version.strip() or "unknown",
            "approval_status": approval_status,
            "visibility": visibility,
        }
        if effective_date is not None:
            data["effective_date"] = effective_date.isoformat()
        with st.spinner("Processing document..."):
            response = requests.post(
                f"{BASE_URL}/ingest",
                files=files,
                data=data,
                headers=headers,
                timeout=120,
            )
        if check_response(response, "Unable to upload the document."):
            result = response.json()
            if result.get("status") == "mock":
                st.info(result.get("message") or "Indexing is not yet connected.")
            elif result.get("status") in ["success", "indexed"]:
                st.success(result.get("message") or "Document indexed successfully.")
            else:
                st.info(result.get("message") or "Indexing has not been confirmed.")

st.subheader("Indexed Documents")
if st.button("Refresh Documents"):
    st.rerun()

response = requests.get(f"{BASE_URL}/documents", headers=headers, timeout=10)
if not check_response(response, "Unable to retrieve documents."):
    st.stop()
data = response.json()

if data.get("status") == "mock":
    st.info(data.get("message") or "Mock response: document registry is not connected.")
documents = data.get("documents") or []
if documents:
    st.dataframe(documents, use_container_width=True, hide_index=True)
else:
    st.info("No indexed documents available.")
