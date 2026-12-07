import streamlit as st
import requests
import uuid
from ui import BASE_URL, setup_page, check_response, show_evidence

user, headers = setup_page("Policy Q&A", "💬")

st.title("Policy Q&A")
st.write("Ask questions about policy documents and receive evidence-grounded answers.")

if "thread_id" not in st.session_state:
    st.session_state["thread_id"] = str(uuid.uuid4())
if "messages" not in st.session_state:
    st.session_state["messages"] = []

if st.sidebar.button("New Chat"):
    st.session_state["thread_id"] = str(uuid.uuid4())
    st.session_state["messages"] = []
    st.rerun()

response = requests.get(f"{BASE_URL}/threads", headers=headers, timeout=10)
if not check_response(response, "Unable to retrieve conversations."):
    st.stop()
threads = response.json().get("threads") or []

st.sidebar.subheader("Previous Conversations")
if not threads:
    st.sidebar.info("No previous conversations.")
for thread in threads:
    if st.sidebar.button(thread, key=f"thread_{thread}"):
        if thread != st.session_state["thread_id"]:
            st.session_state["thread_id"] = thread
            st.session_state["messages"] = []
            st.rerun()

# Reauthorize on every rerun; never render a cached answer after permissions change.
st.session_state["messages"] = []
response = requests.get(
    f"{BASE_URL}/history/{st.session_state['thread_id']}", headers=headers, timeout=10
)
if not check_response(response, "Unable to retrieve conversation history."):
    st.stop()
st.session_state["messages"] = response.json().get("history") or []

for message in st.session_state["messages"]:
    with st.chat_message("user"):
        st.write(message["request"]["question"])
    with st.chat_message("assistant"):
        response_data = message["response"]
        st.markdown(response_data.get("answer", ""))
        show_evidence(response_data)

        trace_id = response_data.get("trace_id")
        if trace_id:
            saved_feedback = []
            feedback_response = requests.get(
                f"{BASE_URL}/feedback/{trace_id}", headers=headers, timeout=10
            )
            if feedback_response.status_code == 404:
                st.info("Feedback is unavailable for this legacy or inaccessible interaction.")
                continue
            if not check_response(feedback_response, "Unable to retrieve feedback."):
                continue
            saved_feedback = feedback_response.json().get("feedback") or []
            own_feedback = {}
            for item in saved_feedback:
                if item["reviewer_id"] == user["user_id"] and item["feedback_type"] == "user":
                    own_feedback = item
            if own_feedback:
                st.caption(f"Saved rating: {own_feedback['rating']}. You can update it below.")
            if st.session_state.pop(f"feedback_saved_{trace_id}", False):
                st.success("Feedback saved successfully.")
            comment = st.text_input(
                "Feedback comment (optional)",
                value=(own_feedback or {}).get("comment") or "",
                key=f"feedback_comment_{trace_id}",
            )
            positive_col, negative_col = st.columns(2)
            positive = positive_col.button("👍", key=f"positive_{trace_id}")
            negative = negative_col.button("👎", key=f"negative_{trace_id}")
            if positive or negative:
                response = requests.post(
                    f"{BASE_URL}/feedback",
                    json={"trace_id": trace_id,
                          "rating": "positive" if positive else "negative",
                          "comment": comment.strip() or None},
                    headers=headers, timeout=10,
                )
                if check_response(response, "Unable to save feedback."):
                    data = response.json()
                    if data.get("status") == "success":
                        st.session_state[f"feedback_saved_{trace_id}"] = True
                        st.rerun()
                    else:
                        st.info(data.get("message") or "Feedback persistence was not confirmed.")

question = st.chat_input("Ask a question about your policies...")
if question and question.strip():
    request_data = {
        "question": question.strip(),
        "thread_id": st.session_state["thread_id"],
    }
    with st.spinner("Retrieving policy evidence..."):
        response = requests.post(
            f"{BASE_URL}/qna", json=request_data, headers=headers, timeout=120
        )
    if check_response(response, "Unable to retrieve an answer."):
        st.session_state["messages"].append(
            {"request": request_data, "response": response.json()}
        )
        st.rerun()
