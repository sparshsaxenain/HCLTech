
from time import perf_counter

from .config import get_llm, MAX_CONTEXT_CHUNKS
from .prompts import COMPARISON_PROMPT

from .rag import (
    RetrievalResult,
    LLMResponse,
    RAGResponse,
    format_context,
    build_citations,
    validate_answer
)


def compare_documents(
    question,
    doc_a_id,
    doc_b_id,
    user_id,
    retriever=None
):

    start = perf_counter()

    try:

        # Step 1: Use Developer A's retrieval function
        if retriever is None:
            from .retrieval import retrieve_context
            retriever = retrieve_context

        # Step 2: Retrieve both documents separately
        result_a = RetrievalResult.model_validate(
            retriever(
                question=question,
                user_id=user_id,
                document_ids=[doc_a_id],
                k=MAX_CONTEXT_CHUNKS
            )
        )

        result_b = RetrievalResult.model_validate(
            retriever(
                question=question,
                user_id=user_id,
                document_ids=[doc_b_id],
                k=MAX_CONTEXT_CHUNKS
            )
        )

        # Keep only passages from the selected documents
        passages_a = [
            p for p in result_a.passages
            if p.document_id == doc_a_id and p.text.strip()
        ][:MAX_CONTEXT_CHUNKS]

        passages_b = [
            p for p in result_b.passages
            if p.document_id == doc_b_id and p.text.strip()
        ][:MAX_CONTEXT_CHUNKS]

        warnings = result_a.warnings + result_b.warnings

        # Step 3: Check evidence
        if not passages_a or not passages_b:
            return RAGResponse(
                status="insufficient_evidence",
                answer="Insufficient evidence from both documents.",
                warnings=warnings
            ).model_dump()

        # Step 4: Initialize structured LLM
        llm = get_llm().with_structured_output(
            LLMResponse,
            method="json_schema"
        )

        chain = COMPARISON_PROMPT | llm

        # Step 5: Generate comparison
        result = chain.invoke({
            "question": question,
            "context_a": format_context(passages_a),
            "context_b": format_context(passages_b),
            "warnings": "\n".join(warnings) or "None"
        })

        warnings += result.warnings

        # Step 6: Handle abstention
        if result.status not in ["answered", "conflict"]:
            return RAGResponse(
                status=result.status,
                answer="Unable to make a supported comparison.",
                warnings=warnings
            ).model_dump()

        # Step 7: Construct citations
        citations = build_citations(
            result.citation_ids,
            passages_a + passages_b
        )

        cited_docs = {
            c.document_id for c in citations
        }

        # Both documents must be cited
        if not {doc_a_id, doc_b_id}.issubset(cited_docs):
            return RAGResponse(
                status="insufficient_evidence",
                answer="Both documents must support the comparison."
            ).model_dump()

        # Step 8: Verify factual claims
        if not validate_answer(result.answer, citations):
            return RAGResponse(
                status="insufficient_evidence",
                answer="The comparison could not be verified."
            ).model_dump()

        # Step 9: Return final response
        return RAGResponse(
            status=result.status,
            answer=result.answer,
            citations=citations,
            warnings=warnings,
            metrics={
                "retrieval_time_ms": (
                    result_a.retrieval_time_ms
                    + result_b.retrieval_time_ms
                ),
                "total_time_ms": round(
                    (perf_counter() - start) * 1000, 2
                )
            }
        ).model_dump()

    except ValueError:
        return RAGResponse(
            status="insufficient_evidence",
            answer="Comparison evidence could not be verified."
        ).model_dump()

    except Exception:
        return RAGResponse(
            status="error",
            answer="Unable to compare documents."
        ).model_dump()
