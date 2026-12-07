
from uuid import uuid4
from unittest.mock import patch

from .config import DATA_DIR, SEED_DIR
from .ingestion import PolicyService


# TEST ONLY. Not real application authorization.
def test_authorizer(user_id):

    return user_id == "test_admin"


def main():

    print("\n===== PHASE 3: END-TO-END TEST =====")

    # Isolated test storage.
    test_dir = DATA_DIR / "phase3_test" / uuid4().hex

    service = PolicyService(
        db_path=test_dir / "policy.db",
        chroma_path=test_dir / "chroma",
        upload_dir=test_dir / "uploads"
    )

    def upload(file, metadata=None):

        return service.ingest_document(
            file=file,
            metadata=metadata,
            user_id="test_admin",
            authorize_upload=test_authorizer
        )

    # ------------------------------------------
    # TEST 1: Original policy document ingestion
    # ------------------------------------------

    real_ids = []

    for filename, version, effective_date in [
        (
            "travel_policy.pdf",
            "34",
            "2023-06-01"
        ),
        (
            "travel_procedures.pdf",
            "2",
            "2025-12-09"
        )
    ]:

        result = upload(
            SEED_DIR / filename,
            {
                "organization": "University of Tennessee",
                "visibility": "public",
                "date_order": "MDY"
            }
        )

        print(f"\nIngesting: {filename}")
        print(result)

        assert result["status"] == "success", result

        assert result["metadata"]["version"] == version

        assert (
            result["metadata"]["effective_date"]
            == effective_date
        )

        real_ids.append(result["document_id"])

    print("\nOriginal policy metadata: PASSED")

    # ------------------------------------------
    # TEST 2: Duplicate detection
    # ------------------------------------------

    count_before = service.store.count()

    duplicate = upload(
        SEED_DIR / "travel_policy.pdf",
        {
            "organization": "University of Tennessee",
            "visibility": "public",
            "date_order": "MDY"
        }
    )

    assert duplicate["status"] == "duplicate"

    assert service.store.count() == count_before

    print("Duplicate detection: PASSED")

    # ------------------------------------------
    # TEST 3: Retrieval from authentic policies
    # ------------------------------------------

    questions = [
        (
            "What class of airfare is reimbursable?",
            "coach"
        ),
        (
            "What documentation is required for airfare?",
            "receipt"
        )
    ]

    hits = 0

    for question, expected_word in questions:

        results = service.retrieve(
            question,
            real_ids,
            k=5
        )

        found = any(
            expected_word in row["text"].lower()
            for row in results
        )

        hits += int(found)

        print(
            f"Retrieval: {question} -> "
            f"{'HIT' if found else 'MISS'}"
        )

    assert hits == len(questions)

    print(
        f"Simple retrieval Hit@5: "
        f"{hits}/{len(questions)}"
    )

    # ------------------------------------------
    # TEST 4: Unseen synthetic policy versions
    # ------------------------------------------

    common = {
        "title": "Travel Policy",
        "policy_id": "TEST-TRAVEL",
        "organization": "Synthetic Evaluation",
        "visibility": "internal"
    }

    v1 = upload(
        (
            "travel.txt",
            b"SECTION 4. Claims\n"
            b"Claims must be submitted within "
            b"30 days of trip completion."
        ),
        {
            **common,
            "version": "1",
            "effective_date": "2024-01-01",
            "approval_status": "superseded",
            "current_status": "historical"
        }
    )

    v2 = upload(
        (
            "travel.txt",
            b"SECTION 4. Claims\n"
            b"Claims must be submitted within "
            b"15 days of trip completion."
        ),
        {
            **common,
            "version": "2",
            "effective_date": "2025-01-01",
            "approval_status": "approved",
            "current_status": "current"
        }
    )

    assert v1["status"] == "success", v1
    assert v2["status"] == "success", v2

    id1 = v1["document_id"]
    id2 = v2["document_id"]

    assert id1 != id2

    doc1 = service.get_document(id1, [id1])
    doc2 = service.get_document(id2, [id2])

    assert doc1["family_id"] == doc2["family_id"]

    versions = service.get_policy_versions(
        doc2["family_id"],
        [id1, id2]
    )

    assert len(versions) == 2

    print("Policy version preservation: PASSED")

    # ------------------------------------------
    # TEST 5: Evaluator's exact synthetic example
    # ------------------------------------------

    question = (
        "When must travel expense claims be submitted?"
    )

    evidence_v1 = service.retrieve(
        question,
        [id1]
    )

    evidence_v2 = service.retrieve(
        question,
        [id2]
    )

    assert any(
        "30 days" in row["text"]
        for row in evidence_v1
    )

    assert any(
        "15 days" in row["text"]
        for row in evidence_v2
    )

    print("Version-specific retrieval: PASSED")

    print("\nCurrent-version evidence:")

    print(evidence_v2[0]["text"])
    print(evidence_v2[0]["metadata"])

    # ------------------------------------------
    # TEST 6: Exact citation lookup
    # ------------------------------------------

    chunk_id = evidence_v2[0]["metadata"]["chunk_id"]

    citation = service.get_chunk(
        chunk_id,
        [id2]
    )

    assert citation is not None

    assert citation["text"] == evidence_v2[0]["text"]

    assert service.get_chunk(
        chunk_id,
        [id1]
    ) is None

    print("Citation lookup and filtering: PASSED")

    # ------------------------------------------
    # TEST 7: Missing metadata
    # ------------------------------------------

    unknown = upload(
        (
            "unknown_policy.txt",
            b"Employees must maintain expense records."
        )
    )

    assert unknown["status"] == "success"

    assert (
        unknown["metadata"]["version"]
        == "unknown"
    )

    assert (
        unknown["metadata"]["effective_date"]
        == "unknown"
    )

    assert (
        unknown["metadata"]["visibility"]
        == "restricted"
    )

    print("Unknown metadata handling: PASSED")

    # ------------------------------------------
    # TEST 8: Invalid document inputs
    # ------------------------------------------

    invalid_files = [
        ("empty.txt", b""),
        ("invalid.pdf", b"Not a valid PDF"),
        ("unsupported.exe", b"unsupported")
    ]

    for file in invalid_files:

        result = upload(file)

        assert result["status"] == "error"

    print("Invalid file handling: PASSED")

    # ------------------------------------------
    # TEST 9: Upload authorization
    # ------------------------------------------

    denied = service.ingest_document(
        ("unauthorized.txt", b"Test policy"),
        user_id="employee",
        authorize_upload=test_authorizer
    )

    assert denied["status"] == "forbidden"

    assert service.retrieve(
        question, []
    ) == []

    assert service.list_documents([]) == []

    print("Access control contract: PASSED")

    # ------------------------------------------
    # TEST 10: Original document access
    # ------------------------------------------

    original = service.get_document_file(
        id2,
        [id2]
    )

    assert b"15 days" in original["content"]

    assert service.get_document_file(
        id2,
        [id1]
    ) is None

    print("Original file and integrity: PASSED")

    # ------------------------------------------
    # TEST 11: Simulated indexing failure
    # ------------------------------------------

    count_before = service.store.count()

    original_index = service.store.index_chunks

    def failing_index(*args, **kwargs):

        original_index(*args, **kwargs)

        raise RuntimeError("Simulated indexing failure")

    recovery_file = (
        "recovery.txt",
        b"SECTION 1. Keep travel receipts."
    )

    with patch.object(
        service.store,
        "index_chunks",
        side_effect=failing_index
    ):

        failed = upload(recovery_file)

    assert failed["status"] == "error"

    assert service.store.count() == count_before

    # Failed uploads should be retryable.
    retried = upload(recovery_file)

    assert retried["status"] == "success"

    print("Indexing failure recovery: PASSED")

    print("\n===== PHASE 3 PASSED =====")


if __name__ == "__main__":
    main()
