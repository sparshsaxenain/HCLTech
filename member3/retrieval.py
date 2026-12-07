"""Adapter from the authorized shared index to the RAG passage contract."""
from time import perf_counter


def retrieve_context(question, user_id, document_ids=None, k=8, *, allowed_document_ids=None):
    from member1 import db
    from member2.ingestion import get_service
    from member4.retrieval import select_approved_documents
    from .config import MAX_CONTEXT_CHUNKS

    start = perf_counter()
    allowed = set(db.get_authorized_document_ids(user_id))
    if allowed_document_ids is not None:
        allowed.intersection_update(allowed_document_ids)
    ids = sorted(allowed if document_ids is None else allowed.intersection(document_ids))
    warnings, passages = [], []
    if ids:
        service = get_service()
        if document_ids is None:
            ids, warnings = select_approved_documents(service.list_documents(ids))
        for item in service.retrieve(question, ids, k=min(k, MAX_CONTEXT_CHUNKS)):
            metadata = item["metadata"]
            if metadata["document_id"] not in ids:
                raise ValueError("Retriever returned unauthorized evidence")
            if item["distance"] > 0.8 or not item["text"].strip():
                continue
            passages.append({
                **{key: metadata.get(key) for key in (
                    "chunk_id", "document_id", "title", "policy_id", "version",
                    "section", "page", "approval_status", "effective_date")},
                "text": item["text"], "score": 1 - item["distance"],
            })
    return {"passages": passages, "warnings": warnings,
            "retrieval_time_ms": round((perf_counter() - start) * 1000, 2)}
