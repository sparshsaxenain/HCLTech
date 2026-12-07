import json
from pathlib import Path
from time import perf_counter

from .rag import ask_question, validate_answer, Citation
from .comparison import compare_documents


def percentage(correct, total):

    if total == 0:
        return None

    return round(correct / total * 100, 2)


def load_dataset():

    path = Path(__file__).parent / "tests" / "dataset.json"

    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)

def mock_retrieval(
    question, user_id, document_ids=None, k=8
):

    passages = [
        {
            "chunk_id": "travel_v1_s4_c1",
            "document_id": "travel_v1",
            "title": "Travel Policy",
            "version": "1",
            "section": "4",
            "text": (
                "Travel claims must be submitted "
                "within 30 days of trip completion."
            )
        },
        {
            "chunk_id": "travel_v2_s4_c1",
            "document_id": "travel_v2",
            "title": "Travel Policy",
            "version": "2",
            "section": "4",
            "text": (
                "Travel claims must be submitted "
                "within 15 days of trip completion."
            )
        }
    ]

    if document_ids is None:

        # Use latest version for normal Q&A
        passages = [
            p for p in passages
            if p["version"] == "2"
        ]

    else:

        # Use explicitly selected documents
        passages = [
            p for p in passages
            if p["document_id"] in document_ids
        ]

    return {
        "passages": passages[:k],
        "warnings": [],
        "retrieval_time_ms": 0
    }


def evaluate_question(test, retriever=None, user_id=2):

    start = perf_counter()

    # Run the appropriate pipeline
    if test["category"] == "comparison":

        response = compare_documents(
            question=test["question"],
            doc_a_id=test["doc_a_id"],
            doc_b_id=test["doc_b_id"],
            user_id=user_id,
            retriever=retriever
        )

    else:

        response = ask_question(
            question=test["question"],
            user_id=user_id,
            retriever=retriever
        )

    latency = (perf_counter() - start) * 1000

    # Check response status
    status_correct = (
        response["status"] == test["expected_status"]
    )

    # Check expected facts
    answer = response["answer"].lower()

    facts_correct = all(
        fact.lower() in answer
        for fact in test["expected_facts"]
    )

    # Extract actual and expected citation IDs
    actual_ids = {
        c["chunk_id"]
        for c in response["citations"]
    }

    expected_ids = set(
        test["expected_citations"]
    )

    # Count correct citations
    correct_citations = len(
        actual_ids & expected_ids
    )

    citations_match = actual_ids == expected_ids

    # Check groundedness using existing verifier
    grounded = None

    if response["status"] == "answered":

        citations = [
            Citation(**c)
            for c in response["citations"]
        ]

        try:
            grounded = validate_answer(
                response["answer"],
                citations
            )
        except Exception:
            grounded = None

    # Overall test result
    passed = (
        status_correct
        and facts_correct
        and citations_match
        and (
            response["status"] != "answered"
            or grounded is True
        )
    )

    return {
        "id": test["id"],
        "category": test["category"],
        "question": test["question"],
        "expected_status": test["expected_status"],
        "actual_status": response["status"],
        "answer": response["answer"],
        "status_correct": status_correct,
        "facts_correct": facts_correct,
        "correct_citations": correct_citations,
        "total_citations": len(actual_ids),
        "citations_match": citations_match,
        "grounded": grounded,
        "latency_ms": round(latency, 2),
        "passed": passed
    }


def run_evaluation(retriever=None, user_id=2):

    dataset = load_dataset()

    results = []

    # Run every test question
    for test in dataset:

        print("Evaluating:", test["id"])

        result = evaluate_question(
            test, retriever, user_id
        )

        results.append(result)

    # Answerable questions
    answerable = [
        r for r in results
        if r["expected_status"] == "answered"
    ]

    # Answer accuracy
    correct_answers = sum(
        r["status_correct"] and r["facts_correct"]
        for r in answerable
    )

    # Citation correctness
    correct_citations = sum(
        r["correct_citations"] for r in results
    )

    total_citations = sum(
        r["total_citations"] for r in results
    )

    # Groundedness
    grounded_results = [
        r for r in results
        if r["grounded"] is not None
    ]

    grounded_count = sum(
        r["grounded"] is True
        for r in grounded_results
    )

    # Expected abstentions
    expected_abstentions = [
        r for r in results
        if r["expected_status"] == "insufficient_evidence"
    ]

    # Actual abstentions
    actual_abstentions = [
        r for r in results
        if r["actual_status"] == "insufficient_evidence"
    ]

    correct_abstentions = sum(
        r["status_correct"]
        for r in expected_abstentions
    )

    # Comparison accuracy
    comparisons = [
        r for r in results
        if r["category"] == "comparison"
    ]

    correct_comparisons = sum(
        r["passed"] for r in comparisons
    )

    # Overall passed tests
    passed = sum(
        r["passed"] for r in results
    )

    # Average response latency
    avg_latency = sum(
        r["latency_ms"] for r in results
    ) / len(results) if results else 0

    # Final evaluation report
    return {
        "total_questions": len(results),
        "passed": passed,
        "failed": len(results) - passed,

        "answer_accuracy": percentage(
            correct_answers, len(answerable)
        ),

        "citation_correctness": percentage(
            correct_citations, total_citations
        ),

        "groundedness": percentage(
            grounded_count, len(grounded_results)
        ),

        "groundedness_tests": len(grounded_results),

        "abstention_precision": percentage(
            correct_abstentions, len(actual_abstentions)
        ),

        "abstention_recall": percentage(
            correct_abstentions, len(expected_abstentions)
        ),

        "comparison_accuracy": percentage(
            correct_comparisons, len(comparisons)
        ),

        "overall_pass_rate": percentage(
            passed, len(results)
        ),

        "average_latency_ms": round(avg_latency, 2),

        "details": results
    }

if __name__ == "__main__":

    report = run_evaluation(
        retriever=mock_retrieval
    )

    print("\nEVALUATION REPORT\n")

    print(json.dumps(report, indent=2))

    output_path = (
        Path(__file__).parent / "evaluation_report.json"
    )

    with open(output_path, "w", encoding="utf-8") as file:

        json.dump(report, file, indent=2)

    print("\nEvaluation report saved.")