import streamlit as st
import requests
from ui import BASE_URL, setup_page, check_response

user, headers = setup_page("Audit Dashboard", "📊", ["admin", "auditor"])

st.title("Audit Dashboard")
st.write("Review policy interactions, supporting evidence and system evaluation results.")
if st.button("Refresh Results"):
    st.rerun()

audit_tab, evaluation_tab = st.tabs(["Audit History", "Evaluation Metrics"])

with audit_tab:
    response = requests.get(f"{BASE_URL}/audit", headers=headers, timeout=10)
    if not check_response(response, "Unable to retrieve audit records."):
        st.stop()
    data = response.json()

    if data.get("status") == "mock":
        st.info(data.get("message") or "Mock response: audit service is not connected.")
    records = data.get("records") or []
    st.caption("Counts cover only the authorized records returned by the backend.")
    columns = st.columns(5)
    columns[0].metric("Total returned interactions", len(records))
    columns[1].metric("Q&A interactions", sum(record.get("operation") == "qna" for record in records))
    columns[2].metric("Comparison interactions", sum(record.get("operation") == "compare" for record in records))
    columns[3].metric("Insufficient evidence interactions", sum(record.get("status") == "insufficient_evidence" for record in records))
    columns[4].metric("Conflict interactions", sum(record.get("status") == "conflict" for record in records))

    operation_filter = st.selectbox("Operation type", ["All", "Q&A", "Compare"])
    operation = {"All": None, "Q&A": "qna", "Compare": "compare"}[operation_filter]
    trace_search = st.text_input("Search trace ID").strip().lower()
    status_filter = st.selectbox(
        "Filter by status",
        ["All", "answered", "insufficient_evidence", "conflict", "clarification_required"],
    )
    search = st.text_input("Search questions").strip().lower()
    filtered_records = [
        record for record in records
        if (status_filter == "All" or record.get("status") == status_filter)
        and (operation is None or record.get("operation") == operation)
        and trace_search in (record.get("trace_id") or "").lower()
        and search in (record.get("question") or "").lower()
    ]

    if not records:
        st.info("No audit records available.")
    elif not filtered_records:
        st.info("No records match the filters.")
    else:
        table = [
            {
                "Trace ID": record.get("trace_id"),
                "User ID": record.get("user_id"),
                "Operation": record.get("operation"),
                "Question": record.get("question"),
                "Response status": record.get("status"),
                "Timestamp": record.get("created_at"),
            }
            for record in filtered_records
        ]
        st.dataframe(table, use_container_width=True, hide_index=True)

    for record in filtered_records:
        with st.expander(f"Interaction: {record.get('trace_id') or 'Unknown trace'}"):
            st.write("Question:", record.get("question") or "")
            st.write("Answer:", record.get("answer") or "")
            st.write("Response status:", record.get("status") or "Unknown")
            st.write("Operation:", record.get("operation"))
            for field in ["document_ids", "retrieved_chunk_ids", "citations",
                          "retrieval_metadata", "feedback"]:
                st.write(field.replace("_", " ").title())
                st.json(record.get(field) or [])
            for warning in record.get("warnings") or []:
                st.warning(warning)
            st.write("Model:", record.get("model_name") or "Unknown")
            st.write("Timestamp:", record.get("created_at") or "Unknown")
            trace_id = record["trace_id"]
            previous_review = {}
            for item in record.get("feedback") or []:
                if item["reviewer_id"] == user["user_id"] and item["feedback_type"] == "reviewer":
                    previous_review = item
            if st.session_state.pop(f"review_saved_{trace_id}", False):
                st.success("Review saved successfully.")
            with st.form(f"review_{trace_id}"):
                rating = st.selectbox(
                    "Review Rating", ["positive", "negative"],
                    index=1 if previous_review.get("rating") == "negative" else 0,
                    key=f"review_rating_{trace_id}",
                )
                comment = st.text_area(
                    "Reviewer Comment", value=previous_review.get("comment") or "",
                    key=f"review_comment_{trace_id}",
                )
                submitted = st.form_submit_button("Submit Review")
            if submitted:
                response = requests.post(
                    f"{BASE_URL}/audit/review",
                    json={"trace_id": trace_id, "rating": rating,
                          "comment": comment.strip() or None},
                    headers=headers, timeout=10,
                )
                if check_response(response, "Unable to save review."):
                    data = response.json()
                    if data.get("status") == "success":
                        st.session_state[f"review_saved_{trace_id}"] = True
                        st.rerun()
                    else:
                        st.info(data.get("message") or "Review persistence was not confirmed.")

with evaluation_tab:
    response = requests.get(f"{BASE_URL}/evaluation", headers=headers, timeout=10)
    if not check_response(response, "Unable to retrieve evaluation results."):
        st.stop()
    data = response.json()

    if data.get("status") == "not_evaluated":
        st.info("Evaluation has not been completed yet.")
    elif data.get("status") == "mock":
        st.info(data.get("message") or "Mock response: evaluation service is not connected.")

    metrics = [
        ("Total test cases", "total_test_cases", False),
        ("Retrieval Recall@K", "retrieval_recall_at_k", True),
        ("Citation correctness", "citation_correctness", True),
        ("Grounded answer accuracy", "grounded_answer_accuracy", True),
        ("Abstention accuracy", "abstention_accuracy", True),
        ("Version accuracy", "version_accuracy", True),
        ("Security leaks", "security_leaks", False),
    ]
    columns = st.columns(3)
    for index, (label, key, is_ratio) in enumerate(metrics):
        value = data.get(key)
        if value is None:
            display_value = "N/A"
        elif is_ratio:
            display_value = f"{value * 100:.1f}%"
        else:
            display_value = value
        columns[index % 3].metric(label, display_value)

    test_results = data.get("test_results") or []
    if test_results:
        st.dataframe(test_results, use_container_width=True, hide_index=True)
    else:
        st.info("No individual test results available.")
