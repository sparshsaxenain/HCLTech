


# ==========================================
# EVALUATION METRICS
# ==========================================

def precision_at_k(retrieved_ids, relevant_ids, k=3):

    top_k = retrieved_ids[:k]

    if len(top_k) == 0:
        return 0.0

    relevant_count = sum(
        1 for passage_id in top_k
        if passage_id in relevant_ids
    )

    return relevant_count / len(top_k)


def recall_at_k(retrieved_ids, relevant_ids, k=3):

    if len(relevant_ids) == 0:
        return 0.0

    top_k = retrieved_ids[:k]

    relevant_count = sum(
        1 for passage_id in top_k
        if passage_id in relevant_ids
    )

    return relevant_count / len(relevant_ids)


def mean_reciprocal_rank(retrieved_ids, relevant_ids):

    for rank, passage_id in enumerate(retrieved_ids, start=1):

        if passage_id in relevant_ids:
            return 1 / rank

    return 0.0


# ==========================================
# PASSAGE IDENTIFICATION
# ==========================================

def get_passage_id(metadata):

    return (
        metadata["document_name"],
        metadata["version"],
        metadata["section"],
        metadata["page"]
    )


def evaluate_authorized(user_id, cases=None, k=3):
    """Evaluate real retrieval against configured labels, scoped to the viewer.

    Generation quality requires separately reviewed labels and is not inferred
    from retrieval scores. Missing labels are reported as not evaluated.
    """
    import json
    import os
    from pathlib import Path
    from member1 import db
    from member3.retrieval import retrieve_context

    report = dict(status="not_evaluated", total_test_cases=0,
                  retrieval_recall_at_k=None, retrieval_precision_at_k=None,
                  mean_reciprocal_rank=None, citation_correctness=None,
                  grounded_answer_accuracy=None, abstention_accuracy=None,
                  version_accuracy=None, security_leaks=None, test_results=[])
    if cases is None:
        path = os.getenv("POLICY_EVALUATION_DATASET")
        if not path:
            return report
        cases = json.loads(Path(path).read_text(encoding="utf-8"))
    allowed = set(db.get_authorized_document_ids(user_id))
    results = []
    for case in cases:
        # Labels must name every source used in the case. Never show inaccessible cases.
        documents = set(case.get("document_ids", []))
        if not documents or not documents.issubset(allowed):
            continue
        data = retrieve_context(case["question"], user_id, k=k)
        passages = data["passages"]
        ids = [p["chunk_id"] for p in passages]
        relevant = set(case["relevant_chunk_ids"])
        results.append({
            "question": case["question"],
            "precision_at_k": precision_at_k(ids, relevant, k),
            "recall_at_k": recall_at_k(ids, relevant, k),
            "mrr": mean_reciprocal_rank(ids, relevant),
            "security_leaks": sum(p["document_id"] not in allowed for p in passages),
            "abstention_correct": not ids if not relevant else None,
        })
    if results:
        report.update(status="retrieval_evaluated", total_test_cases=len(results),
                      test_results=results,
                      security_leaks=sum(r["security_leaks"] for r in results))
        for output, source in (("retrieval_recall_at_k", "recall_at_k"),
                               ("retrieval_precision_at_k", "precision_at_k"),
                               ("mean_reciprocal_rank", "mrr")):
            report[output] = sum(r[source] for r in results) / len(results)
    return report


# ==========================================
# EVALUATION DATASET
# ==========================================

test_questions = [

    {
        "question": "How many days are allowed for travel claims?",
        "relevant_ids": {
            ("Travel Policy", "2", "Section 4", 3)
        }
    },

    {
        "question": "Is manager approval required for international travel?",
        "relevant_ids": {
            ("Travel Policy", "2", "Section 5", 4)
        }
    },

    {
        "question": "What is the accommodation allowance rule?",
        "relevant_ids": {
            ("Travel Policy", "2", "Section 6", 5)
        }
    }

]


# ==========================================
# RUN ACTUAL RETRIEVAL EVALUATION
# ==========================================

def main():
    from .retrieval import retrieve_chunks
    all_precision = []
    all_recall = []
    all_mrr = []

    print("\n" + "=" * 50)
    print("ACTUAL RETRIEVAL EVALUATION")
    print("=" * 50)


    for i, test in enumerate(test_questions, start=1):

        question = test["question"]
        relevant_ids = test["relevant_ids"]

        print("\nQuestion", i, ":", question)

        # Retrieve actual passages from ChromaDB
        results = retrieve_chunks(
            question,
            user_role="employee",
            top_k=3
        )

        # Convert retrieved passages into IDs
        retrieved_ids = [
            get_passage_id(result["metadata"])
            for result in results
        ]

        # Calculate metrics
        precision = precision_at_k(
            retrieved_ids, relevant_ids, k=3
        )

        recall = recall_at_k(
            retrieved_ids, relevant_ids, k=3
        )

        mrr = mean_reciprocal_rank(
            retrieved_ids, relevant_ids
        )

        all_precision.append(precision)
        all_recall.append(recall)
        all_mrr.append(mrr)

        print("Retrieved passages:", len(results))

        for rank, result in enumerate(results, start=1):
            print(
                f"Rank {rank}:",
                result["metadata"]["document_name"],
                "|",
                result["metadata"]["section"],
                "|",
                "Version:",
                result["metadata"]["version"]
            )

        print("Precision@3:", round(precision, 3))
        print("Recall@3:", round(recall, 3))
        print("MRR:", round(mrr, 3))


    # ==========================================
    # FINAL AVERAGE RESULTS
    # ==========================================

    print("\n" + "=" * 50)
    print("FINAL EVALUATION RESULTS")
    print("=" * 50)

    print(
        "Average Precision@3:",
        round(sum(all_precision) / len(all_precision), 3)
    )

    print(
        "Average Recall@3:",
        round(sum(all_recall) / len(all_recall), 3)
    )

    print(
        "Average MRR:",
        round(sum(all_mrr) / len(all_mrr), 3)
    )


if __name__ == "__main__":
    main()
