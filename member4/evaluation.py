
from retrieval import retrieve_chunks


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
