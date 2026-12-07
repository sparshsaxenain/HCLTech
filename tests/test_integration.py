"""Real API/SQLite/Chroma integration, with deterministic embeddings and LLM."""
import importlib
import json
import re
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableLambda


@pytest.fixture
def system(tmp_path, monkeypatch):
    from member1 import db
    from member2 import ingestion, vector_store
    from member3 import rag, comparison

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "policy.db")
    monkeypatch.setattr(ingestion, "create_chunks", lambda docs: docs)
    monkeypatch.setattr(vector_store, "embed_texts", lambda texts: [[1., 0., 0.] for _ in texts])
    monkeypatch.setattr(vector_store, "embed_query", lambda question: [1., 0., 0.])
    service = ingestion.PolicyService(db.DB_PATH, tmp_path / "chroma", tmp_path / "uploads")
    monkeypatch.setattr(ingestion, "get_service", lambda: service)
    api = importlib.import_module("member1.main")
    db.init_db()

    validator = RunnableLambda(lambda prompt: SimpleNamespace(text="YES"))
    validator.with_structured_output = lambda *args, **kwargs: RunnableLambda(
        lambda prompt: rag.LLMResponse(
            status="answered", answer="Claims must be submitted within 15 days.",
            citation_ids=list(dict.fromkeys(re.findall(r"Source ID: ([^\n]+)", prompt.to_string()))),
            warnings=[]))
    monkeypatch.setattr(rag, "get_llm", lambda: validator)
    monkeypatch.setattr(comparison, "get_llm", lambda: validator)
    client = TestClient(api.app)
    headers = {}
    for role in ("admin", "employee", "auditor"):
        response = client.post("/login", json={"username": role, "password": role + "123"})
        assert response.status_code == 200
        headers[role] = {"Authorization": "Bearer " + response.json()["token"]}
    return client, headers, service, db


def upload(system, version="2", status="approved", visibility="internal", policy_id="travel"):
    client, headers, _, _ = system
    response = client.post("/ingest", headers=headers["admin"],
        data={"title": "Travel", "policy_id": policy_id, "organization": "Test",
              "version": version, "approval_status": status, "visibility": visibility},
        files={"file": ("policy.txt", f"Version {version}: Claims must be submitted within 15 days. {policy_id}", "text/plain")})
    assert response.status_code == 200, response.text
    return response.json()


def ask(system, role="employee"):
    client, headers, _, _ = system
    return client.post("/qna", headers=headers[role],
                       json={"question": "When are claims due?", "thread_id": str(uuid.uuid4())})


def test_upload_answer_audit_feedback_and_duplicate(system):
    client, headers, _, _ = system
    document = upload(system)
    assert upload(system)["status"] == "duplicate"
    listed = client.get("/documents", headers=headers["employee"]).json()["documents"]
    assert [d["document_id"] for d in listed] == [document["document_id"]]
    response = ask(system)
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["status"] == "answered"
    assert answer["citations"][0]["document_id"] == document["document_id"]
    audit = client.get("/audit/" + answer["trace_id"], headers=headers["auditor"]).json()
    assert audit["retrieved_chunk_ids"] == [answer["citations"][0]["chunk_id"]]
    assert audit["retrieval_metadata"]["retrieved_passages"] == answer["citations"]
    history = client.get("/history/" + answer["thread_id"], headers=headers["employee"]).json()
    assert history["history"][0]["response"] == answer
    assert client.post("/feedback", headers=headers["employee"],
        json={"trace_id": answer["trace_id"], "rating": "positive"}).status_code == 200


def test_restricted_documents_filtered_before_vector_query(system, monkeypatch):
    client, headers, service, _ = system
    public = upload(system)
    restricted = upload(system, policy_id="secret", visibility="restricted")
    original = service.store.retrieve
    seen = []
    def retrieve(question, document_ids, k):
        seen.extend(document_ids)
        return original(question, document_ids, k)
    monkeypatch.setattr(service.store, "retrieve", retrieve)
    assert ask(system).json()["status"] == "answered"
    assert seen == [public["document_id"]]
    assert restricted["document_id"] not in seen
    assert client.post("/compare", headers=headers["employee"], json={
        "document_a_id": public["document_id"], "document_b_id": restricted["document_id"],
        "question": "Compare deadlines"}).status_code == 403
    assert client.get("/audit", headers=headers["employee"]).status_code == 403
    assert client.get("/documents").status_code == 401
    assert client.post("/ingest", headers=headers["employee"],
        data={"title": "No", "policy_id": "no"},
        files={"file": ("no.txt", "No upload")}).status_code == 403


def test_version_selection_and_explicit_comparison(system):
    client, headers, _, _ = system
    older = upload(system, "1", "superseded")
    current = upload(system)
    answer = ask(system).json()
    assert {c["document_id"] for c in answer["citations"]} == {current["document_id"]}
    response = client.post("/compare", headers=headers["employee"], json={
        "document_a_id": older["document_id"], "document_b_id": current["document_id"],
        "question": "Compare deadlines"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "answered"
    assert len(result["citations"]) == 2
    assert result["document_a_excerpt"] and result["document_b_excerpt"]
    upload(system, "3", "approved")
    assert ask(system).json()["status"] == "insufficient_evidence"


def test_no_documents_and_model_failure_are_auditable(system, monkeypatch):
    client, headers, _, _ = system
    empty = ask(system).json()
    assert empty["status"] == "insufficient_evidence"
    assert client.get("/audit/" + empty["trace_id"], headers=headers["admin"]).status_code == 200
    upload(system)
    from member3 import rag
    def unavailable():
        raise RuntimeError("Model unavailable")
    monkeypatch.setattr(rag, "get_llm", unavailable)
    result = ask(system).json()
    assert result["status"] == "insufficient_evidence"
    assert not result["citations"]
    assert client.get("/audit/" + result["trace_id"], headers=headers["admin"]).status_code == 200


def test_evaluation_uses_authorized_real_index(system, monkeypatch, tmp_path):
    client, headers, service, _ = system
    doc = upload(system)
    chunk = service.retrieve("claims", [doc["document_id"]])[0]["metadata"]["chunk_id"]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps([
        {"question": "claims", "document_ids": [doc["document_id"]], "relevant_chunk_ids": [chunk]},
        {"question": "hidden", "document_ids": ["unauthorized"], "relevant_chunk_ids": ["hidden"]}]))
    monkeypatch.setenv("POLICY_EVALUATION_DATASET", str(path))
    report = client.get("/evaluation", headers=headers["auditor"]).json()
    assert report["total_test_cases"] == 1
    assert report["retrieval_recall_at_k"] == 1
    assert report["security_leaks"] == 0
    assert report["grounded_answer_accuracy"] is None


def test_fabricated_citations_rejected_and_clarification_returned(system, monkeypatch):
    from member3 import rag
    upload(system)
    model = RunnableLambda(lambda prompt: SimpleNamespace(text="YES"))
    model.with_structured_output = lambda *a, **kw: RunnableLambda(lambda prompt:
        rag.LLMResponse(status="answered", answer="Invented", citation_ids=["fabricated"], warnings=[]))
    monkeypatch.setattr(rag, "get_llm", lambda: model)
    answer = ask(system).json()
    assert answer["status"] == "insufficient_evidence"
    assert answer["citations"] == []
    model.with_structured_output = lambda *a, **kw: RunnableLambda(lambda prompt:
        rag.LLMResponse(status="clarification_required", answer="Which trip?", citation_ids=[], warnings=[]))
    answer = ask(system).json()
    assert answer["status"] == "clarification_required"
    assert answer["answer"] == "Which trip?"


def test_revoked_visibility_hides_existing_history(system):
    client, headers, service, _ = system
    doc = upload(system)
    answer = ask(system).json()
    with service.registry.connect() as connection:
        connection.execute("UPDATE policy_documents SET visibility='restricted' WHERE document_id=?",
                           (doc["document_id"],))
    history = client.get("/history/" + answer["thread_id"], headers=headers["employee"]).json()
    assert history["history"] == []
    assert client.get("/feedback/" + answer["trace_id"], headers=headers["employee"]).status_code == 404
    assert ask(system).json()["status"] == "insufficient_evidence"
