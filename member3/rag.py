
from typing import Literal, Optional
from time import perf_counter

from pydantic import BaseModel, Field

from .config import get_llm, MAX_CONTEXT_CHUNKS
from .prompts import QA_PROMPT, VALIDATION_PROMPT

# -------------------------------------------
# 1. Allowed response statuses
# -------------------------------------------

Status = Literal[
    "answered",
    "insufficient_evidence",
    "conflict",
    "clarification_required",
    "error"
]


# -------------------------------------------
# 2. Individual retrieved policy passage
# -------------------------------------------

class Passage(BaseModel):

    chunk_id: str
    document_id: str

    title: str
    text: str

    policy_id: Optional[str] = None
    version: Optional[str] = None
    section: Optional[str] = None
    page: Optional[int] = None

    approval_status: str = "unknown"
    effective_date: Optional[str] = None

    score: Optional[float] = None


# -------------------------------------------
# 3. Retrieval response from Developer A
# -------------------------------------------

class RetrievalResult(BaseModel):

    passages: list[Passage]

    warnings: list[str] = Field(
        default_factory=list
    )

    retrieval_time_ms: float = 0.0


# -------------------------------------------
# 4. Raw structured response from LLM
# -------------------------------------------

class LLMResponse(BaseModel):

    status: Literal[
        "answered",
        "insufficient_evidence",
        "conflict",
        "clarification_required"
    ] = Field(
        description="Whether the evidence supports an answer"
    )

    answer: str = Field(
        description="Answer supported only by supplied evidence"
    )

    citation_ids: list[str] = Field(
        description="Supporting chunk IDs from supplied evidence"
    )

    warnings: list[str] = Field(
        description="Evidence limitations or policy conflicts"
    )


# -------------------------------------------
# 5. Validated citation
# -------------------------------------------

class Citation(BaseModel):

    chunk_id: str
    document_id: str

    title: str

    version: Optional[str] = None
    section: Optional[str] = None
    page: Optional[int] = None

    excerpt: str


# -------------------------------------------
# 6. Final response returned to Streamlit
# -------------------------------------------

class RAGResponse(BaseModel):

    status: Status

    answer: str

    citations: list[Citation] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )

    audit_id: Optional[int] = None

    metrics: dict[str, float] = Field(
        default_factory=dict
    )


def format_context(passages):

    context = ""

    for passage in passages:

        context += f"""
Source ID: {passage.chunk_id}
Document: {passage.title}
Version: {passage.version}
Section: {passage.section}
Approval status: {passage.approval_status}
Effective date: {passage.effective_date}
Content: {passage.text}

"""

    return context

def build_citations(citation_ids, passages):

    citations = []

    for citation_id in citation_ids:

        found = False

        for passage in passages:

            if passage.chunk_id == citation_id:

                citation = Citation(
                    chunk_id=passage.chunk_id,
                    document_id=passage.document_id,
                    title=passage.title,
                    version=passage.version,
                    section=passage.section,
                    page=passage.page,
                    excerpt=passage.text
                )

                citations.append(citation)
                found = True
                break

        if not found:
            raise ValueError("Invalid citation ID")

    return citations

def validate_answer(answer, citations):

    context = ""

    for citation in citations:
        context += citation.excerpt + "\n"

    if not context.strip():
        return False

    llm = get_llm()

    chain = VALIDATION_PROMPT | llm

    result = chain.invoke({
        "context": context,
        "answer": answer
    })

    return result.text.strip().upper() == "YES"

def generate_answer(question, passages, warnings=None):

    warnings = warnings or []

    # Step 1: Select non-empty passages
    passages = [
        p for p in passages if p.text.strip()
    ][:MAX_CONTEXT_CHUNKS]

    # Step 2: Check if evidence is available
    if not passages:
        return RAGResponse(
            status="insufficient_evidence",
            answer="No supporting policy evidence found.",
            warnings=warnings
        )

    # Step 3: Prepare the context
    context = format_context(passages)

    # Step 4: Initialize the LLM
    llm = get_llm()

    # Step 5: Enable structured output
    structured_llm = llm.with_structured_output(
        LLMResponse,
        method="json_schema"
    )

    # Step 6: Create the LangChain pipeline
    chain = QA_PROMPT | structured_llm

    # Step 7: Generate the answer
    result = chain.invoke({
        "question": question,
        "context": context,
        "warnings": "\n".join(warnings) or "None"
    })

    # Step 8: Validate citation IDs
    try:
        citations = build_citations(
            result.citation_ids,
            passages
        )
    except ValueError:
        return RAGResponse(
            status="insufficient_evidence",
            answer="The generated citations could not be verified.",
            warnings=warnings
        )

    # Reject factual answers without citations
    if result.status in ["answered", "conflict"] and not citations:
        return RAGResponse(
            status="insufficient_evidence",
            answer="No valid supporting citations found.",
            warnings=warnings
        )

    
        # Abstain when evidence is insufficient
    if result.status == "insufficient_evidence":
        return RAGResponse(
            status="insufficient_evidence",
            answer="Not enough policy evidence to answer.",
            warnings=warnings + result.warnings
        )

    # Verify factual claims against cited evidence
    if result.status in ["answered", "conflict"]:

        if not validate_answer(result.answer, citations):

            return RAGResponse(
                status="insufficient_evidence",
                answer="The generated answer could not be verified.",
                warnings=warnings + [
                    "Evidence validation failed"
                ]
            )

    # Clarification requests also need a response (previously returned None).
    return RAGResponse(
        status=result.status,
        answer=result.answer,
        citations=citations,
        warnings=warnings + result.warnings
    )


def ask_question(question, user_id, retriever=None):

    start_time = perf_counter()

    if not question.strip():
        return RAGResponse(
            status="clarification_required",
            answer="Please enter a valid question."
        ).model_dump()

    try:

        # Use real retrieval unless a test retriever is supplied
        if retriever is None:
            from .retrieval import retrieve_context
            retriever = retrieve_context

        # Retrieve documents
        raw_data = retriever(
            question=question,
            user_id=user_id,
            k=8
        )

        # Validate retrieval data
        retrieval = RetrievalResult.model_validate(
            raw_data
        )

        # Measure generation time
        generation_start = perf_counter()

        # Generate the answer
        response = generate_answer(
            question,
            retrieval.passages,
            retrieval.warnings
        )

        # Calculate performance metrics
        response.metrics = {
            "retrieval_time_ms": retrieval.retrieval_time_ms,

            "generation_time_ms": round(
                (perf_counter() - generation_start) * 1000,
                2
            ),

            "total_time_ms": round(
                (perf_counter() - start_time) * 1000,
                2
            )
        }

    except Exception:

        response = RAGResponse(
            status="error",
            answer="Unable to process the question."
        )

    return response.model_dump()


if __name__ == "__main__":

    import json

    def mock_retrieval(question, user_id, k=8):

        return {
            "passages": [
                {
                    "chunk_id": "travel_v2_s4_c1",
                    "document_id": "travel_v2",
                    "title": "Travel Policy",
                    "version": "2",
                    "section": "4",
                    "text": (
                        "Travel expense claims must be "
                        "submitted within 15 days of "
                        "trip completion."
                    )
                }
            ],
            "warnings": [],
            "retrieval_time_ms": 0
        }

    while True:

        question = input("\nEnter question: ")

        if question.lower() == "exit":
            break

        response = ask_question(
            question,
            user_id=2,
            retriever=mock_retrieval
        )

        print(json.dumps(response, indent=2))
