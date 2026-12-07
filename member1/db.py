import sqlite3
import json
import secrets
import hashlib
from contextlib import closing

from pathlib import Path
from datetime import datetime, timedelta, timezone


from runtime_config import SQLITE_PATH

DB_PATH = SQLITE_PATH
SESSION_EXPIRY_HOURS = 8


def get_db_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    return conn


# Small helpers keep the same database code from being repeated.
def read_rows(sql, values=()):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(sql, values)
    rows = cursor.fetchall()
    conn.close()
    return rows


def read_row(sql, values=()):
    rows = read_rows(sql, values)
    if rows:
        return rows[0]
    return None


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'employee', 'auditor')),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            expires_at TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS qna_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trace_id TEXT UNIQUE NOT NULL,
            user_id INTEGER NOT NULL,
            thread_id TEXT NOT NULL,
            request TEXT NOT NULL,
            response TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trace_id TEXT UNIQUE NOT NULL,
            user_id INTEGER NOT NULL,
            thread_id TEXT,
            operation TEXT NOT NULL CHECK (operation IN ('qna', 'compare')),
            question TEXT NOT NULL,
            request TEXT NOT NULL,
            response TEXT NOT NULL,
            status TEXT NOT NULL,
            retrieved_chunk_ids TEXT NOT NULL DEFAULT '[]',
            document_ids TEXT NOT NULL DEFAULT '[]',
            retrieval_metadata TEXT NOT NULL DEFAULT '{}',
            model_name TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trace_id TEXT NOT NULL,
            reviewer_id INTEGER NOT NULL,
            feedback_type TEXT NOT NULL CHECK (feedback_type IN ('user', 'reviewer')),
            rating TEXT NOT NULL CHECK (rating IN ('positive', 'negative')),
            comment TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (trace_id) REFERENCES audit_logs(trace_id),
            FOREIGN KEY (reviewer_id) REFERENCES users(id),
            UNIQUE (trace_id, reviewer_id, feedback_type)
        )
    """)
    conn.commit()
    conn.close()
    seed_users()


def hash_password(password: str, salt: str):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), 600_000
    ).hex()


def seed_users():
    conn = get_db_connection()
    cursor = conn.cursor()
    users = [
        ("admin", "admin123", "admin"),
        ("employee", "employee123", "employee"),
        ("auditor", "auditor123", "auditor"),
    ]
    for username, password, role in users:
        salt = secrets.token_hex(16)
        password_hash = hash_password(password, salt)
        cursor.execute("""
            INSERT OR IGNORE INTO users (username, password_hash, salt, role)
            VALUES (?, ?, ?, ?)
        """, (username, password_hash, salt, role))
    conn.commit()
    conn.close()


def authenticate_user(username: str, password: str):
    user = read_row("SELECT * FROM users WHERE username = ?", (username,))
    if user is None:
        return None
    password_hash = hash_password(password, user["salt"])
    if password_hash != user["password_hash"]:
        return None
    return {"user_id": user["id"], "username": user["username"], "role": user["role"]}


def get_user_by_id(user_id: int):
    user = read_row(
        "SELECT id AS user_id, username, role FROM users WHERE id = ?", (user_id,)
    )
    return dict(user) if user is not None else None


def create_session(user_id: int):
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=SESSION_EXPIRY_HOURS)
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO sessions (token_hash, user_id, expires_at)
        VALUES (?, ?, ?)
    """, (token_hash, user_id, expires_at.isoformat()))
    conn.commit()
    conn.close()
    return token


def validate_session(token: str):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    session = read_row("""
        SELECT users.id AS user_id, users.username, users.role, sessions.expires_at
        FROM sessions
        JOIN users ON sessions.user_id = users.id
        WHERE sessions.token_hash = ?
    """, (token_hash,))
    if session is None:
        return None
    if datetime.fromisoformat(session["expires_at"]) <= datetime.now(timezone.utc):
        return None
    return {
        "user_id": session["user_id"],
        "username": session["username"],
        "role": session["role"],
    }


def delete_session(token: str):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
    conn.commit()
    conn.close()


def save_qna_history(user_id: int, request, response, conn=None):
    own_connection = conn is None
    conn = conn or get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO qna_history (trace_id, user_id, thread_id, request, response)
        VALUES (?, ?, ?, ?, ?)
    """, (
        str(response.trace_id),
        user_id,
        str(request.thread_id),
        request.model_dump_json(),
        response.model_dump_json(),
    ))
    history_id = cursor.lastrowid
    if own_connection:
        conn.commit()
        conn.close()
    return history_id


def get_qna_history(user_id: int, thread_id: str):
    rows = read_rows("""
        SELECT request, response FROM qna_history
        WHERE user_id = ? AND thread_id = ?
        ORDER BY created_at ASC, id ASC
    """, (user_id, thread_id))
    history = [
        {"request": json.loads(row["request"]), "response": json.loads(row["response"])}
        for row in rows
    ]
    return [record for record in history if can_access_history(user_id, record)]


def get_qna_history_by_trace_id(user_id: int, trace_id: str):
    row = read_row("""
        SELECT * FROM qna_history WHERE user_id = ? AND trace_id = ?
    """, (user_id, trace_id))
    if row is None:
        return None
    record = dict(row)
    record["request"] = json.loads(record["request"])
    record["response"] = json.loads(record["response"])
    return record if can_access_history(user_id, record) else None


def get_user_threads(user_id: int):
    rows = read_rows("""
        SELECT thread_id FROM qna_history
        WHERE user_id = ?
        GROUP BY thread_id
        ORDER BY MAX(created_at) DESC
    """, (user_id,))
    return [row["thread_id"] for row in rows]


# Member 2: replace only this adapter with the authoritative registry lookup.
def get_document_registry():
    from member2.document_registry import DocumentRegistry
    return DocumentRegistry(DB_PATH).list_indexed()


def get_allowed_visibilities(user_id: int):
    user = get_user_by_id(user_id)
    if user and user["role"] in ["admin", "auditor"]:
        return ["public", "internal", "restricted"]
    if user and user["role"] == "employee":
        return ["public", "internal"]
    return []


def get_authorized_documents(user_id: int):
    allowed = get_allowed_visibilities(user_id)
    if not allowed:
        return []
    documents = get_document_registry()
    fields = ("document_id", "policy_id", "title", "version", "approval_status",
              "effective_date", "visibility")
    result = []
    for document in documents:
        if document.get("document_id") and document.get("visibility") in allowed:
            item = {}
            for key in fields:
                item[key] = document.get(key)
            result.append(item)
    return result


def get_authorized_document_ids(user_id: int):
    return [document["document_id"] for document in get_authorized_documents(user_id)]


def can_access_document(user_id: int, document_id: str):
    return document_id in get_authorized_document_ids(user_id)


def can_access_documents(user_id: int, document_ids: list):
    if not document_ids:
        return False
    allowed = set(get_authorized_document_ids(user_id))
    return all(document_id in allowed for document_id in document_ids)


SAFE_RESPONSES = {
    "no_evidence_qna": (
        "No eligible policy evidence was found for this question.",
        "Check policy approval/version metadata or ask a more specific question.",
    ),
    "no_evidence_compare": (
        "No supporting passages were found for this comparison.",
        "The selected documents did not provide sufficient evidence.",
    ),
    "unavailable_qna": (
        "No supported answer is available. Check the policy evidence and model configuration.",
        "The retrieval or generation service could not produce a verified answer.",
    ),
    "unavailable_compare": (
        "No supported comparison is available. Check the policy evidence and model configuration.",
        "The retrieval or generation service could not produce a verified comparison.",
    ),
    "mock_qna": (
        "The policy retrieval service is not yet connected.",
        "Mock response: RAG pipeline is not integrated.",
    ),
    "mock_compare": (
        "The policy comparison service is not yet connected.",
        "Mock response: comparison pipeline is not integrated.",
    ),
    "no_documents_qna": (
        "No authorized policy documents are available.",
        "No document evidence was retrieved.",
    ),
    "rejected_qna": (
        "The answer could not be verified against authorized evidence.",
        "Evidence validation failed. No generated evidence is shown.",
    ),
    "rejected_compare": (
        "The comparison could not be verified against authorized evidence.",
        "Evidence validation failed. No generated evidence is shown.",
    ),
}


def is_evidence_free_response(response: dict, state: str):
    expected = SAFE_RESPONSES.get(state)
    operation = "compare" if state.endswith("_compare") else "qna"
    fields = {"status", "citations", "warnings", "trace_id"}
    if operation == "qna":
        fields.update(["answer", "thread_id"])
    else:
        fields.update(["comparison", "document_a_id", "document_b_id",
                       "document_a_excerpt", "document_b_excerpt"])
    return bool(
        expected and set(response) == fields
        and response.get("answer" if operation == "qna" else "comparison") == expected[0]
        and response.get("status") == "insufficient_evidence"
        and response.get("warnings") == [expected[1]]
        and response.get("citations") == []
        and response.get("document_a_excerpt") is None
        and response.get("document_b_excerpt") is None
    )


def validate_evidence(user_id, response, document_ids, chunk_ids, metadata):
    # retrieved_passages must come from the retriever, never from LLM-generated JSON.
    if not isinstance(document_ids, list) or not isinstance(chunk_ids, list):
        return False
    if not isinstance(metadata, dict):
        return False
    if not all(isinstance(value, str) and value for value in document_ids + chunk_ids):
        return False
    if not document_ids and not chunk_ids:
        state = metadata.get("evidence_state", "")
        return metadata == {"evidence_state": state} and is_evidence_free_response(response, state)
    if not document_ids or not chunk_ids or not can_access_documents(user_id, document_ids):
        return False
    passages = metadata.get("retrieved_passages")
    if not isinstance(passages, list) or not passages:
        return False
    by_chunk = {}
    for passage in passages:
        if not isinstance(passage, dict):
            return False
        chunk_id = passage.get("chunk_id")
        if (not isinstance(chunk_id, str) or not chunk_id or chunk_id in by_chunk
                or passage.get("document_id") not in document_ids
                or not isinstance(passage.get("excerpt"), str) or not passage["excerpt"]):
            return False
        by_chunk[chunk_id] = passage
    if set(by_chunk) != set(chunk_ids):
        return False
    if {passage["document_id"] for passage in passages} != set(document_ids):
        return False
    citations = response.get("citations")
    if not isinstance(citations, list):
        return False
    for citation in citations:
        if not isinstance(citation, dict):
            return False
        passage = by_chunk.get(citation.get("chunk_id"))
        if not passage or any(citation.get(key) != passage.get(key) for key in
                              ["document_id", "title", "version", "section", "page"]):
            return False
        excerpt = citation.get("excerpt")
        if not isinstance(excerpt, str) or not excerpt or excerpt not in passage["excerpt"]:
            return False
    for side in ["a", "b"]:
        excerpt = response.get(f"document_{side}_excerpt")
        if excerpt is not None and not any(
            passage["document_id"] == response.get(f"document_{side}_id")
            and isinstance(excerpt, str) and excerpt and excerpt in passage["excerpt"]
            for passage in passages
        ):
            return False
    return True


def _clean_audit_metadata(value):
    if isinstance(value, list):
        return [_clean_audit_metadata(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        name = key.lower().replace("_", "").replace("-", "")
        secret = False
        for word in ["password", "token", "apikey", "authorization", "secret"]:
            if word in name:
                secret = True
        if not secret:
            result[key] = _clean_audit_metadata(item)
    return result


def save_audit_log(user_id: int, operation: str, request, response,
                   retrieved_chunk_ids=None, document_ids=None,
                   retrieval_metadata=None, model_name=None, conn=None):
    own_connection = conn is None
    conn = conn or get_db_connection()
    cursor = conn.cursor()
    thread_id = getattr(response, "thread_id", None)
    cursor.execute("""
        INSERT INTO audit_logs (
            trace_id, user_id, thread_id, operation, question, request,
            response, status, retrieved_chunk_ids, document_ids,
            retrieval_metadata, model_name
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        str(response.trace_id), user_id, str(thread_id) if thread_id else None,
        operation, request.question, request.model_dump_json(),
        response.model_dump_json(), response.status,
        json.dumps(retrieved_chunk_ids or []), json.dumps(document_ids or []),
        json.dumps(_clean_audit_metadata(retrieval_metadata or {})), model_name,
    ))
    audit_id = cursor.lastrowid
    if own_connection:
        conn.commit()
        conn.close()
    return audit_id


def save_qna_interaction(user_id, request, response, retrieved_chunk_ids=None,
                         document_ids=None, retrieval_metadata=None, model_name=None):
    with closing(get_db_connection()) as conn, conn:
        save_qna_history(user_id, request, response, conn=conn)
        audit_id = save_audit_log(
            user_id, "qna", request, response, retrieved_chunk_ids, document_ids,
            retrieval_metadata, model_name, conn=conn,
        )
        conn.commit()
        return audit_id


def _read_audit(trace_id):
    row = read_row("SELECT * FROM audit_logs WHERE trace_id = ?", (trace_id,))
    if row is None:
        return None
    record = dict(row)
    for field in ["request", "response", "document_ids", "retrieved_chunk_ids", "retrieval_metadata"]:
        record[field] = json.loads(record[field])
    if (not isinstance(record["request"], dict) or not isinstance(record["response"], dict)
            or not isinstance(record["retrieval_metadata"], dict)
            or not isinstance(record["document_ids"], list)
            or not isinstance(record["retrieved_chunk_ids"], list)):
        return None
    return record


def get_accessible_interaction(user_id: int, trace_id: str, own_only=False):
    user = get_user_by_id(user_id)
    record = _read_audit(trace_id)
    if not user or not record:
        return None
    if record["user_id"] != user_id and (own_only or user["role"] not in ["admin", "auditor"]):
        return None
    response = record["response"]
    if not isinstance(response, dict) or not isinstance(record["request"], dict):
        return None
    if response.get("trace_id") != trace_id:
        return None
    if record["operation"] == "compare":
        selected = [record["request"].get("document_a_id"), record["request"].get("document_b_id")]
        if not can_access_documents(user_id, selected):
            return None
        if selected != [response.get("document_a_id"), response.get("document_b_id")]:
            return None
        if any(doc not in selected for doc in record["document_ids"]):
            return None
    if not validate_evidence(user_id, response, record["document_ids"],
                             record["retrieved_chunk_ids"], record["retrieval_metadata"]):
        return None
    return record


def can_access_history(user_id: int, record: dict):
    response = record["response"]
    trace_id = response.get("trace_id")
    audit = _read_audit(trace_id)
    if audit is None:
        return is_evidence_free_response(response, "mock_qna")
    authorized = get_accessible_interaction(user_id, trace_id, own_only=True)
    return bool(authorized and authorized["operation"] == "qna"
                and authorized["response"] == response
                and authorized["request"] == record["request"])


def _format_audit(user_id, record):
    response = record["response"]
    return {
        "trace_id": record["trace_id"], "user_id": record["user_id"],
        "thread_id": record["thread_id"], "operation": record["operation"],
        "question": record["question"],
        "answer": response.get("answer", response.get("comparison", "")),
        "status": record["status"], "citations": response.get("citations", []),
        "warnings": response.get("warnings", []),
        "retrieved_chunk_ids": record["retrieved_chunk_ids"],
        "document_ids": record["document_ids"],
        "retrieval_metadata": record["retrieval_metadata"],
        "model_name": record["model_name"], "created_at": record["created_at"],
        "feedback": get_feedback(user_id, record["trace_id"]),
    }


def get_audit_logs(user_id: int):
    user = get_user_by_id(user_id)
    if not user or user["role"] not in ["admin", "auditor"]:
        return []
    rows = read_rows("SELECT trace_id FROM audit_logs ORDER BY created_at DESC, id DESC")
    records = []
    for row in rows:
        record = get_accessible_interaction(user_id, row["trace_id"])
        if record:
            records.append(_format_audit(user_id, record))
    return records


def get_audit_log_by_trace_id(user_id: int, trace_id: str):
    user = get_user_by_id(user_id)
    if not user or user["role"] not in ["admin", "auditor"]:
        return None
    record = get_accessible_interaction(user_id, trace_id)
    return _format_audit(user_id, record) if record else None


def _save_feedback(reviewer_id, trace_id, rating, comment, feedback_type):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO feedback (trace_id, reviewer_id, feedback_type, rating, comment)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (trace_id, reviewer_id, feedback_type) DO UPDATE SET
            rating = excluded.rating, comment = excluded.comment,
            created_at = CURRENT_TIMESTAMP
    """, (trace_id, reviewer_id, feedback_type, rating, comment))
    cursor.execute("""
        SELECT id FROM feedback
        WHERE trace_id = ? AND reviewer_id = ? AND feedback_type = ?
    """, (trace_id, reviewer_id, feedback_type))
    feedback_id = cursor.fetchone()["id"]
    conn.commit()
    conn.close()
    return feedback_id


def save_feedback(user_id: int, trace_id: str, rating: str, comment=None):
    if rating not in ["positive", "negative"]:
        return None
    if not get_accessible_interaction(user_id, trace_id, own_only=True):
        return None
    return _save_feedback(user_id, trace_id, rating, comment, "user")


def save_reviewer_feedback(reviewer_id: int, trace_id: str, rating: str, comment=None):
    if rating not in ["positive", "negative"]:
        return None
    if not get_audit_log_by_trace_id(reviewer_id, trace_id):
        return None
    return _save_feedback(reviewer_id, trace_id, rating, comment, "reviewer")


def get_feedback(user_id: int, trace_id: str):
    if not get_accessible_interaction(user_id, trace_id):
        return []
    user = get_user_by_id(user_id)
    conn = get_db_connection()
    cursor = conn.cursor()
    sql = """
        SELECT feedback.reviewer_id, users.username, feedback.feedback_type,
               feedback.rating, feedback.comment, feedback.created_at
        FROM feedback JOIN users ON users.id = feedback.reviewer_id
        WHERE feedback.trace_id = ?
    """
    params = [trace_id]
    if user["role"] not in ["admin", "auditor"]:
        sql += " AND feedback.reviewer_id = ? AND feedback.feedback_type = 'user'"
        params.append(user_id)
    sql += " ORDER BY feedback.created_at ASC, feedback.id ASC"
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]
