
import sys

from .config import SEED_DIR, DATA_DIR
from .parsers import parse_document
from .chunking import create_chunks
from .vector_store import VectorStore


def main():

    print("\n===== PHASE 2: VECTOR INDEXING =====")

    # Isolated persistent database for Phase 2 testing.
    store = VectorStore(
        db_path=DATA_DIR / "chroma_phase2"
    )

    policy_files = sorted(
        SEED_DIR.glob("*.pdf")
    )

    if not policy_files:
        raise FileNotFoundError(
            "No policy PDFs found in seed_documents."
        )

    document_ids = []

    query_only = "--query-only" in sys.argv

    for file_path in policy_files:

        document_id = f"demo_{file_path.stem}"

        document_ids.append(document_id)

        if query_only:
            continue

        print(f"\nProcessing: {file_path.name}")

        content = file_path.read_bytes()

        documents = parse_document(
            file_path.name,
            content
        )

        chunks = create_chunks(documents)

        print(f"Generated chunks: {len(chunks)}")

        indexed_count = store.index_chunks(
            document_id,
            chunks
        )

        print(f"Indexed chunks: {indexed_count}")

    print("\n===== DATABASE STATUS =====")

    print("Total indexed chunks:", store.count())

    # Semantic retrieval test
    question = (
        "What class of airfare can employees "
        "claim reimbursement for?"
    )

    print("\n===== SEMANTIC RETRIEVAL =====")
    print("Question:", question)

    results = store.retrieve(
        question=question,
        document_ids=document_ids,
        k=5
    )

    for rank, result in enumerate(results, start=1):

        metadata = result["metadata"]

        print("\n" + "=" * 60)

        print(f"Result: {rank}")
        print(f"Distance: {result['distance']:.4f}")
        print("Source:", metadata.get("source"))
        print("Page:", metadata.get("page"))
        print("Section:", metadata.get("section"))
        print("Chunk ID:", metadata.get("chunk_id"))

        print("\nEvidence:")
        print(result["text"])

    # Verify that relevant evidence was found.
    assert results, "No passages retrieved."

    assert any(
        "coach" in result["text"].lower()
        for result in results
    ), "Expected airfare evidence was not retrieved."

    # Verify filtered retrieval.
    allowed_id = document_ids[0]

    filtered_results = store.retrieve(
        question,
        document_ids=[allowed_id],
        k=3
    )

    assert filtered_results

    assert all(
        result["metadata"]["document_id"] == allowed_id
        for result in filtered_results
    ), "Document filtering failed."

    print("\nDocument filtering: PASSED")

    # Verify fail-closed behavior.
    assert store.retrieve(
        question,
        document_ids=[]
    ) == []

    print("Empty document access: PASSED")

    print("\n===== PHASE 2 PASSED =====")


if __name__ == "__main__":
    main()
