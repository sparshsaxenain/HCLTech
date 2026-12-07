import streamlit as st
import requests
from ui import BASE_URL, setup_page, check_response, show_evidence

user, headers = setup_page("Compare Policies", "⚖️")

st.title("Compare Policies")
st.write("Compare clauses across policy documents and identify differences between versions.")

response = requests.get(f"{BASE_URL}/documents", headers=headers, timeout=10)
if not check_response(response, "Unable to retrieve documents."):
    st.session_state.pop("comparison_result", None)
    st.stop()
data = response.json()

if data.get("status") == "mock":
    st.info(data.get("message") or "Mock response: document registry is not connected.")
documents = data.get("documents") or []
documents_by_id = {document["document_id"]: document for document in documents}
document_ids = list(documents_by_id)
cached_result = st.session_state.get("comparison_result")
if cached_result:
    sources = [cached_result.get("document_a_id"), cached_result.get("document_b_id")]
    sources += [citation.get("document_id") for citation in cached_result.get("citations") or []]
    if any(document_id not in documents_by_id for document_id in sources):
        st.session_state.pop("comparison_result", None)
# A changed registry/role invalidates results, including uncited context documents.
permissions = (user["role"], documents)
if st.session_state.get("comparison_permissions") != permissions:
    st.session_state.pop("comparison_result", None)
    st.session_state["comparison_permissions"] = permissions
if len(document_ids) < 2:
    st.session_state.pop("comparison_result", None)
    st.info("At least two accessible policy documents are required for comparison.")
    st.stop()


def document_label(document_id):
    document = documents_by_id[document_id]
    return (
        f"{document.get('title') or document_id} - "
        f"Version {document.get('version') or 'Unknown'}"
    )


col1, col2 = st.columns(2)
with col1:
    document_a_id = st.selectbox("Document A", document_ids, format_func=document_label)
    document_a = documents_by_id[document_a_id]
    st.write("Version:", document_a.get("version") or "Unknown")
    st.write("Effective date:", document_a.get("effective_date") or "Unknown")
    st.write("Approval status:", document_a.get("approval_status") or "Unknown")
with col2:
    document_b_id = st.selectbox(
        "Document B", document_ids, index=1, format_func=document_label
    )
    document_b = documents_by_id[document_b_id]
    st.write("Version:", document_b.get("version") or "Unknown")
    st.write("Effective date:", document_b.get("effective_date") or "Unknown")
    st.write("Approval status:", document_b.get("approval_status") or "Unknown")

question = st.text_area(
    "What would you like to compare?",
    placeholder="Compare the travel expense submission deadline.",
)
comparison_inputs = (document_a_id, document_b_id, question)
if st.session_state.get("comparison_inputs") != comparison_inputs:
    st.session_state.pop("comparison_result", None)
    st.session_state["comparison_inputs"] = comparison_inputs

if st.button("Compare Documents"):
    st.session_state.pop("comparison_result", None)
    if document_a_id == document_b_id:
        st.error("Choose two different documents.")
    elif not question.strip():
        st.error("Enter a comparison question.")
    else:
        with st.spinner("Comparing policy evidence..."):
            response = requests.post(
                f"{BASE_URL}/compare",
                json={
                    "document_a_id": document_a_id,
                    "document_b_id": document_b_id,
                    "question": question.strip(),
                },
                headers=headers,
                timeout=120,
            )
        if response.status_code == 403:
            st.error("You do not have permission to access one or both selected documents.")
        elif check_response(response, "Unable to compare documents."):
            st.session_state["comparison_result"] = response.json()

result = st.session_state.get("comparison_result")
if result:
    st.subheader("Comparison Result")
    col1, col2 = st.columns(2)
    with col1:
        st.write(document_label(document_a_id))
        st.write("Approval status:", document_a.get("approval_status") or "Unknown")
        st.write(result.get("document_a_excerpt") or "No supporting passage available.")
    with col2:
        st.write(document_label(document_b_id))
        st.write("Approval status:", document_b.get("approval_status") or "Unknown")
        st.write(result.get("document_b_excerpt") or "No supporting passage available.")

    st.subheader("Summary of Differences")
    st.markdown(result.get("comparison", ""))
    show_evidence(result)
