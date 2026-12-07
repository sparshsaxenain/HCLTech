
from .config import SEED_DIR
from .ingestion import ingest_document


def local_seed_authorizer(user_id):
    """Local developer initialization only."""

    return user_id == "local_seed"


def main():

    # Explicit list of known public source documents.
    policies = [
        "travel_policy.pdf",
        "travel_procedures.pdf"
    ]

    for filename in policies:

        path = SEED_DIR / filename

        result = ingest_document(
            file=path,

            metadata={
                "organization": "University of Tennessee",
                "date_order": "MDY",
                "visibility": "public",
                "approval_status": "unknown",
                "current_status": "unknown"
            },

            user_id="local_seed",

            authorize_upload=local_seed_authorizer
        )

        print(f"\nDocument: {filename}")
        print(result)


if __name__ == "__main__":
    main()
