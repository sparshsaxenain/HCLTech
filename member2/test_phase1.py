
import sys
from pathlib import Path

from .config import SEED_DIR
from .parsers import parse_document
from .chunking import create_chunks


def main():

    if len(sys.argv) > 1:
        file_path = Path(sys.argv[1])
    else:
        file_path = SEED_DIR / "travel_policy.pdf"

    print("\n===== DOCUMENT PROCESSING =====")
    print(f"File: {file_path.name}")

    # Read the original document
    content = file_path.read_bytes()

    # Extract text and source metadata
    documents = parse_document(
        file_path.name,
        content
    )

    print(f"Extracted sections: {len(documents)}")

    print(
        "Total characters:",
        sum(len(d.page_content) for d in documents)
    )

    # Generate smaller passages
    chunks = create_chunks(documents)

    print(f"\nTotal chunks: {len(chunks)}")

    # Display first three chunks
    for chunk in chunks[:3]:

        print("\n" + "=" * 50)

        print("Metadata:")
        print(chunk.metadata)

        print("\nContent:")
        print(chunk.page_content)

    # Basic validation
    assert len(chunks) > 0

    assert all(
        chunk.page_content.strip()
        for chunk in chunks
    )

    assert all(
        chunk.metadata["token_count"] <= 256
        for chunk in chunks
    )

    if file_path.suffix.lower() == ".pdf":
        assert all(
            chunk.metadata["page"] >= 1
            for chunk in chunks
        )

    print("\n===== PHASE 1 PASSED =====")


if __name__ == "__main__":
    main()
