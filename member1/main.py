import uuid

from typing import Optional, List, Literal
from fastapi import FastAPI, HTTPException, Depends, Header, UploadFile, File, Form
from pydantic import BaseModel, Field, ValidationError

from member1 import db


app = FastAPI(
    title="PolicyAssist AI",
    description="Policy Document Q&A and Compliance Evidence Assistant",
)
db.init_db()


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    user_id: int
    username: str
    role: str
    token: str


class Citation(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    version: Optional[str] = None
    section: Optional[str] = None
    page: Optional[int] = None
    excerpt: str


class AskRequest(BaseModel):
    question: str
    thread_id: uuid.UUID


class AskResponse(BaseModel):
    answer: str
    status: Literal[
        "answered", "insufficient_evidence", "conflict", "clarification_required"
    ]
    citations: List[Citation] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    trace_id: uuid.UUID
    thread_id: uuid.UUID


class CompareRequest(BaseModel):
    document_a_id: str
    document_b_id: str
    question: str


class CompareResponse(BaseModel):
    document_a_id: str
    document_b_id: str
    document_a_excerpt: Optional[str] = None
    document_b_excerpt: Optional[str] = None
    comparison: str
    status: Literal[
        "answered", "insufficient_evidence", "conflict", "clarification_required"
    ]
    citations: List[Citation] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    trace_id: uuid.UUID


class FeedbackRequest(BaseModel):
    trace_id: uuid.UUID
    rating: Literal["positive", "negative"]
    comment: Optional[str] = None


def get_current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")
    token = authorization.split(" ", 1)[1].strip()
    user = db.validate_session(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired session.")
    return user


def require_admin(user=Depends(get_current_user)):
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


def require_auditor(user=Depends(get_current_user)):
    if user["role"] not in ["admin", "auditor"]:
        raise HTTPException(status_code=403, detail="Auditor or admin access required.")
    return user


def retrieve_policy_result(operation, request, user_id, allowed_document_ids, metadata_filter):
    from member1.pipeline import run_policy
    return run_policy(operation, request, user_id, allowed_document_ids, metadata_filter)


def prepare_policy_response(operation, request, user_id, allowed_document_ids):
    response_model = AskResponse if operation == "qna" else CompareResponse
    text_field = "answer" if operation == "qna" else "comparison"
    identifiers = {"trace_id": uuid.uuid4()}
    if operation == "qna":
        identifiers["thread_id"] = request.thread_id
    else:
        identifiers["document_a_id"] = request.document_a_id
        identifiers["document_b_id"] = request.document_b_id
    state = "no_documents_qna" if not allowed_document_ids else f"unavailable_{operation}"
    result = None
    if allowed_document_ids:
        result = retrieve_policy_result(
            operation, request, user_id, allowed_document_ids,
            {"document_id": {"$in": allowed_document_ids}},
        )
    if result is not None:
        state = f"rejected_{operation}"
        if (isinstance(result, dict) and result.get("status") == "insufficient_evidence"
                and result.get("retrieved_chunk_ids") == []):
            state = f"no_evidence_{operation}"
        if isinstance(result, dict):
            fields = {text_field: result.get(text_field), "status": result.get("status"),
                      "citations": result.get("citations", []),
                      "warnings": result.get("warnings", []), **identifiers}
            if operation == "compare":
                fields["document_a_excerpt"] = result.get("document_a_excerpt")
                fields["document_b_excerpt"] = result.get("document_b_excerpt")
            try:
                response = response_model(**fields)
            except ValidationError:
                response = None
            documents = result.get("document_ids")
            chunks = result.get("retrieved_chunk_ids")
            metadata = result.get("retrieval_metadata")
            if (response is not None and isinstance(documents, list)
                    and all(document in allowed_document_ids for document in documents)
                    and db.validate_evidence(user_id, response.model_dump(mode="json"),
                                          documents, chunks, metadata)):
                return response, chunks, documents, metadata, result.get("model_name")
    text, warning = db.SAFE_RESPONSES[state]
    response = response_model(
        **identifiers, **{text_field: text}, status="insufficient_evidence",
        citations=[], warnings=[warning],
    )
    return response, [], [], {"evidence_state": state}, None


@app.post("/login", response_model=LoginResponse)
def login(request: LoginRequest):
    user = db.authenticate_user(request.username, request.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    token = db.create_session(user["user_id"])
    return {**user, "token": token}


@app.post("/logout")
def logout(
    authorization: Optional[str] = Header(default=None),
    user=Depends(get_current_user),
):
    token = authorization.split(" ", 1)[1].strip()
    db.delete_session(token)
    return {"status": "success", "message": "Logged out successfully."}


@app.get("/me")
def get_user(user=Depends(get_current_user)):
    return user


@app.get("/health")
def health_check():
    conn = db.get_db_connection()
    conn.execute("SELECT 1")
    conn.close()
    return {"status": "healthy"}


@app.post("/ingest")
def ingest_document_endpoint(
    file: UploadFile = File(...),
    title: str = Form(...),
    policy_id: str = Form(...),
    organization: str = Form("default"),
    version: str = Form("unknown"),
    effective_date: Optional[str] = Form(None),
    approval_status: str = Form("unknown"),
    visibility: str = Form("internal"),
    user=Depends(require_admin),
):
    filename = (file.filename or "").lower()
    if not filename.endswith((".pdf", ".docx", ".txt")):
        raise HTTPException(status_code=400, detail="Only PDF, DOCX and TXT files are supported.")
    if visibility not in ["internal", "restricted"]:
        raise HTTPException(status_code=400, detail="Invalid document visibility.")
    if approval_status not in ["approved", "draft", "superseded", "unknown"]:
        raise HTTPException(status_code=400, detail="Invalid approval status.")
    metadata = {
        "title": title.strip(),
        "policy_id": policy_id.strip(),
        "organization": organization.strip(),
        "version": version.strip() or "unknown",
        "effective_date": (effective_date or "").strip() or None,
        "approval_status": approval_status,
        "visibility": visibility,
    }
    if not all(metadata[key] for key in ("title", "policy_id", "organization")):
        raise HTTPException(status_code=400, detail="Title, policy ID and organization are required.")
    from member2.config import MAX_FILE_SIZE
    from member2.ingestion import ingest_document
    content = file.file.read(MAX_FILE_SIZE + 1)
    if not content or len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="Upload a nonempty file of at most 20 MB.")
    result = ingest_document(
        (filename, content), metadata, user["user_id"],
        authorize_upload=lambda user_id: (db.get_user_by_id(user_id) or {}).get("role") == "admin",
    )
    if result["status"] in {"error", "forbidden"}:
        raise HTTPException(status_code=400 if result["status"] == "error" else 403,
                            detail=result["message"])
    return result


@app.get("/documents")
def get_documents_endpoint(user=Depends(get_current_user)):
    return {"status": "success", "documents": db.get_authorized_documents(user["user_id"])}


@app.post("/qna", response_model=AskResponse)
def ask_question(request: AskRequest, user=Depends(get_current_user)):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    allowed_document_ids = db.get_authorized_document_ids(user["user_id"])
    response, chunks, documents, metadata, model_name = prepare_policy_response(
        "qna", request, user["user_id"], allowed_document_ids
    )
    db.save_qna_interaction(
        user["user_id"], request, response, chunks, documents, metadata, model_name
    )
    return response


@app.get("/threads")
def user_threads_endpoint(user=Depends(get_current_user)):
    threads = db.get_user_threads(user["user_id"])
    return {"user_id": user["user_id"], "threads": threads}


@app.get("/history/{thread_id}")
def qna_history_endpoint(thread_id: uuid.UUID, user=Depends(get_current_user)):
    history = db.get_qna_history(user["user_id"], str(thread_id))
    return {"user_id": user["user_id"], "thread_id": str(thread_id), "history": history}


@app.get("/history/trace/{trace_id}")
def history_by_trace_endpoint(trace_id: uuid.UUID, user=Depends(get_current_user)):
    record = db.get_qna_history_by_trace_id(user["user_id"], str(trace_id))
    if record is None:
        raise HTTPException(status_code=404, detail="History record not found.")
    return record


@app.post("/compare", response_model=CompareResponse)
def compare_documents_endpoint(request: CompareRequest, user=Depends(get_current_user)):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Comparison question cannot be empty.")
    if request.document_a_id.strip() == request.document_b_id.strip():
        raise HTTPException(status_code=400, detail="Choose two different documents.")
    selected_document_ids = [request.document_a_id, request.document_b_id]
    if not db.can_access_documents(user["user_id"], selected_document_ids):
        raise HTTPException(status_code=403, detail="Document access denied.")
    response, chunks, documents, metadata, model_name = prepare_policy_response(
        "compare", request, user["user_id"], selected_document_ids
    )
    if not db.can_access_documents(user["user_id"], selected_document_ids):
        raise HTTPException(status_code=403, detail="Document access denied.")
    db.save_audit_log(
        user["user_id"], "compare", request, response,
        chunks, documents, metadata, model_name,
    )
    return response


@app.get("/audit")
def audit_endpoint(user=Depends(require_auditor)):
    return {"status": "success", "records": db.get_audit_logs(user["user_id"])}


@app.get("/audit/{trace_id}")
def audit_by_trace_endpoint(trace_id: uuid.UUID, user=Depends(require_auditor)):
    record = db.get_audit_log_by_trace_id(user["user_id"], str(trace_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Audit record not found.")
    return record


@app.post("/feedback")
def feedback_endpoint(request: FeedbackRequest, user=Depends(get_current_user)):
    saved = db.save_feedback(user["user_id"], str(request.trace_id), request.rating, request.comment)
    if saved is None:
        raise HTTPException(status_code=404, detail="Interaction not found.")
    return {"status": "success", "message": "Feedback saved successfully."}


@app.post("/audit/review")
def review_audit_endpoint(request: FeedbackRequest, user=Depends(require_auditor)):
    saved = db.save_reviewer_feedback(
        user["user_id"], str(request.trace_id), request.rating, request.comment
    )
    if saved is None:
        raise HTTPException(status_code=404, detail="Audit record not found.")
    return {"status": "success", "message": "Review saved successfully."}


@app.get("/feedback/{trace_id}")
def get_feedback_endpoint(trace_id: uuid.UUID, user=Depends(get_current_user)):
    if db.get_accessible_interaction(user["user_id"], str(trace_id)) is None:
        raise HTTPException(status_code=404, detail="Interaction not found.")
    return {"trace_id": str(trace_id), "feedback": db.get_feedback(user["user_id"], str(trace_id))}


@app.get("/evaluation")
def evaluation_endpoint(user=Depends(require_auditor)):
    from member4.evaluation import evaluate_authorized
    return evaluate_authorized(user["user_id"])
