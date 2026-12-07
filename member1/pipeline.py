"""Connect generated responses to independently captured retrieval evidence."""
from member3.retrieval import retrieve_context


def run_policy(operation, request, user_id, allowed_document_ids, metadata_filter):
    from member3.rag import ask_question
    from member3.comparison import compare_documents
    from member3.config import LLM_MODEL

    if metadata_filter != {"document_id": {"$in": allowed_document_ids}}:
        raise ValueError("Invalid authorization filter")
    evidence = {}

    def retriever(question, user_id, document_ids=None, k=8):
        data = retrieve_context(question, user_id, document_ids, k,
                                allowed_document_ids=allowed_document_ids)
        for passage in data["passages"]:
            if passage["document_id"] not in allowed_document_ids:
                raise ValueError("Evidence outside request authorization")
            evidence[passage["chunk_id"]] = {
                **{key: passage.get(key) for key in (
                    "chunk_id", "document_id", "title", "version", "section", "page")},
                "excerpt": passage["text"],
            }
        return data

    if operation == "qna":
        result = ask_question(request.question, user_id, retriever=retriever)
    else:
        result = compare_documents(request.question, request.document_a_id,
                                   request.document_b_id, user_id, retriever=retriever)
        result["comparison"] = result.pop("answer")
        for side in ("a", "b"):
            doc_id = getattr(request, f"document_{side}_id")
            result[f"document_{side}_excerpt"] = next(
                (p["excerpt"] for p in evidence.values() if p["document_id"] == doc_id), None)
    if result["status"] == "error":
        return None
    result.update(
        retrieved_chunk_ids=list(evidence),
        document_ids=list(dict.fromkeys(p["document_id"] for p in evidence.values())),
        retrieval_metadata={"retrieved_passages": list(evidence.values()),
                            "metrics": result.get("metrics", {})},
        model_name=LLM_MODEL,
    )
    return result
