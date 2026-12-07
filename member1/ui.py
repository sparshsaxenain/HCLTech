import streamlit as st
import requests
import os

BASE_URL = os.getenv("POLICY_API_URL", "http://localhost:8000").rstrip("/")


def check_response(response, message):
    if response.status_code == 401:
        st.session_state.clear()
        st.switch_page("ui.py")
        st.stop()
    if response.status_code == 403:
        st.error("Access denied.")
        return False
    if response.status_code == 400:
        st.error(response.json().get("detail", message))
        return False
    if response.status_code >= 300:
        st.error(message)
        return False
    return True


def setup_page(title, icon, roles=None):
    st.set_page_config(page_title=title, page_icon=icon, layout="wide")
    st.markdown(
        "<style>[data-testid='stSidebarNav'] {display: none;}</style>",
        unsafe_allow_html=True,
    )
    if not st.session_state.get("token"):
        st.switch_page("ui.py")
        st.stop()

    headers = {"Authorization": f"Bearer {st.session_state['token']}"}
    response = requests.get(f"{BASE_URL}/me", headers=headers, timeout=10)
    if not check_response(response, "Unable to check your session."):
        st.stop()
    user = response.json()
    st.session_state.update(user)

    st.sidebar.title("PolicyAssist AI")
    st.sidebar.write(f"User: {user['username']}")
    st.sidebar.write(f"Role: {user['role']}")
    st.sidebar.page_link("pages/qna.py", label="Q&A")
    st.sidebar.page_link("pages/compare.py", label="Compare Policies")
    if user["role"] == "admin":
        st.sidebar.page_link("pages/ingest.py", label="Ingest Documents")
    if user["role"] in ["admin", "auditor"]:
        st.sidebar.page_link("pages/audit.py", label="Audit Dashboard")
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        requests.post(f"{BASE_URL}/logout", headers=headers, timeout=10)
        st.switch_page("ui.py")
        st.stop()

    if roles and user["role"] not in roles:
        st.error("You do not have permission to access this page.")
        st.stop()
    return user, headers


def show_evidence(data):
    st.caption(f"Status: {data.get('status', 'Unknown')}")
    if data.get("trace_id"):
        st.caption(f"Trace ID: {data['trace_id']}")
    if data.get("status") == "conflict":
        st.warning("Conflicting policy evidence.")
    if data.get("status") in ["insufficient_evidence", "clarification_required"]:
        st.info(data["status"].replace("_", " ").capitalize())
    for citation in data.get("citations") or []:
        label = f"{citation.get('title') or 'Unknown'} - Version {citation.get('version') or 'Unknown'}"
        with st.expander(label):
            st.write("Section:", citation.get("section") or "Unknown")
            if citation.get("page") is not None:
                st.write("Page:", citation["page"])
            st.write(citation.get("excerpt") or "")
    for warning in data.get("warnings") or []:
        st.warning(warning)


def login_page():
    st.set_page_config(
        page_title="PolicyAssist AI", page_icon="📋",
        layout="wide", initial_sidebar_state="collapsed",
    )
    if st.session_state.get("token") and st.session_state.get("user_id") is not None:
        st.switch_page("pages/qna.py")
        st.stop()
    st.markdown(
        "<style>[data-testid='stSidebarNav'] {display: none;}</style>",
        unsafe_allow_html=True,
    )
    st.title("PolicyAssist AI")
    st.write("Ask questions about policy documents and find compliance evidence.")
    st.subheader("Login")
    with st.form("login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Login")
    if submitted:
        response = requests.post(
            f"{BASE_URL}/login",
            json={"username": username, "password": password}, timeout=10,
        )
        if response.status_code == 200:
            st.session_state.clear()
            st.session_state.update(response.json())
            st.switch_page("pages/qna.py")
        elif response.status_code == 401:
            st.error("Invalid username or password.")
        else:
            st.error("Login failed.")


if __name__ == "__main__":
    login_page()
