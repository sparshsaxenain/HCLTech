
import hashlib
import json
from pathlib import Path
from uuid import uuid4
from functools import lru_cache

from .config import (
    SQLITE_PATH,
    CHROMA_DIR,
    UPLOAD_DIR,
    TOP_K,
    MAX_FILE_SIZE
)

from .parsers import parse_document
from .metadata import extract_metadata
from .chunking import create_chunks
from .vector_store import VectorStore
from .document_registry import DocumentRegistry


def read_file(file):
    """Support local files, uploaded files and byte tuples."""

    if isinstance(file, (str, Path)):

        path = Path(file)

        if path.stat().st_size > MAX_FILE_SIZE:
            raise ValueError("File exceeds size limit.")

        return path.name, path.read_bytes()

    # Useful for backend testing.
    if isinstance(file, tuple):

        filename, content = file

        return Path(filename).name, content

    # Streamlit UploadedFile object.
    if hasattr(file, "getvalue"):

        return Path(file.name).name, file.getvalue()

    raise ValueError("Unsupported file input.")


def generate_file_hash(content):
    """Generate a SHA-256 document fingerprint."""

    return hashlib.sha256(content).hexdigest()


def generate_family_id(metadata, document_id):
    """Group revisions only when policy identity is known."""

    organization = metadata["organization"]
    policy_id = metadata["policy_id"]

    if (
        organization == "unknown"
        or policy_id == "unknown"
    ):
        return document_id

    identity = json.dumps([
        organization.casefold(),
        policy_id.casefold()
    ])

    return hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()


class PolicyService:

    def __init__(
        self,
        db_path=SQLITE_PATH,
        chroma_path=CHROMA_DIR,
        upload_dir=UPLOAD_DIR
    ):

        self.registry = DocumentRegistry(db_path)

        self.store = VectorStore(chroma_path)

        self.upload_dir = Path(upload_dir)

        self.upload_dir.mkdir(
            parents=True,
            exist_ok=True
        )


    def ingest_document(
        self,
        file,
        metadata=None,
        user_id=None,
        *,
        authorize_upload=None
    ):
        """Validate, register and index a policy."""

        # Fail closed until Member 4 provides
        # a trusted backend authorization function.
        if (
            user_id is None
            or authorize_upload is None
            or not authorize_upload(user_id)
        ):
            return {
                "status": "forbidden",
                "message": "Upload permission denied."
            }

        document_id = str(uuid4())

        reserved = False
        saved_path = None

        try:

            # 1. Read original document.
            filename, content = read_file(file)

            # 2. Generate document fingerprint.
            file_hash = generate_file_hash(content)

            # 3. Parse text and source metadata.
            documents = parse_document(
                filename,
                content
            )

            # 4. Extract and confirm policy metadata.
            policy_metadata = extract_metadata(
                filename,
                documents,
                metadata
            )

            # 5. Identify the policy family.
            family_id = generate_family_id(
                policy_metadata,
                document_id
            )

            # Use a generated filename to avoid collisions.
            extension = Path(filename).suffix.lower()

            saved_path = self.upload_dir / (
                document_id + extension
            )

            record = {
                **policy_metadata,

                "document_id": document_id,
                "family_id": family_id,

                "filename": filename,
                "file_path": str(saved_path.resolve()),
                "file_hash": file_hash,

                "uploaded_by": str(user_id)
            }

            # 6. Check duplicates and reserve document.
            existing = self.registry.reserve_document(
                record
            )

            if existing:

                return {
                    "status": "duplicate",
                    "document_id": existing["document_id"],
                    "index_status": existing["index_status"],
                    "message": (
                        "Identical policy already registered."
                    )
                }

            reserved = True

            # 7. Preserve the original document.
            saved_path.write_bytes(content)

            # 8. Generate chunks.
            chunks = create_chunks(documents)

            if not chunks:
                raise ValueError("No chunks generated.")

            # 9. Add policy identity to each passage.
            vector_metadata = {
                **policy_metadata,
                "family_id": family_id,
                "file_hash": file_hash
            }

            # 10. Generate embeddings and index.
            chunk_count = self.store.index_chunks(
                document_id=document_id,
                chunks=chunks,
                document_metadata=vector_metadata
            )

            # 11. Make document available for retrieval.
            self.registry.update_status(
                document_id,
                "indexed",
                chunk_count
            )

            return {
                "status": "success",
                "document_id": document_id,
                "chunk_count": chunk_count,
                "metadata": policy_metadata,
                "message": "Policy indexed successfully."
            }

        except Exception:

            # Hide incomplete documents from retrieval.
            if reserved:

                try:
                    self.registry.update_status(
                        document_id,
                        "failed"
                    )
                except Exception:
                    # A pending record remains unavailable.
                    pass

                # Clean up incomplete vector data.
                try:
                    self.store.delete_document(
                        document_id
                    )
                except Exception:
                    pass

                # Remove the failed original upload.
                if saved_path is not None:
                    try:
                        saved_path.unlink(
                            missing_ok=True
                        )
                    except OSError:
                        pass

            # Do not expose document content in errors.
            return {
                "status": "error",
                "message": (
                    "Ingestion failed. Check the file "
                    "format, metadata and database setup."
                )
            }


    def list_documents(self, document_ids):
        """Return authorized, successfully indexed policies."""

        if not document_ids:
            return []

        rows = self.registry.list_indexed(
            list(document_ids)
        )

        # Do not expose local file paths to frontend.
        return [
            {
                key: value
                for key, value in row.items()
                if key != "file_path"
            }
            for row in rows
        ]


    def get_document(
        self,
        document_id,
        document_ids
    ):

        if document_id not in (document_ids or []):
            return None

        rows = self.list_documents([document_id])

        return rows[0] if rows else None


    def retrieve(
        self,
        question,
        document_ids,
        k=TOP_K
    ):
        """Search only allowed and ready documents."""

        ready_documents = self.list_documents(
            document_ids
        )

        ready_ids = [
            doc["document_id"]
            for doc in ready_documents
        ]

        return self.store.retrieve(
            question=question,
            document_ids=ready_ids,
            k=k
        )


    def get_chunk(
        self,
        chunk_id,
        document_ids
    ):

        ready_ids = [
            doc["document_id"]
            for doc in self.list_documents(document_ids)
        ]

        return self.store.get_chunk(
            chunk_id,
            ready_ids
        )


    def get_policy_versions(
        self,
        family_id,
        document_ids
    ):
        """List permitted revisions of the same policy."""

        return [
            doc
            for doc in self.list_documents(document_ids)
            if doc["family_id"] == family_id
        ]


    def get_document_file(
        self,
        document_id,
        document_ids
    ):
        """Return an authorized original document."""

        if document_id not in (document_ids or []):
            return None

        rows = self.registry.list_indexed(
            [document_id]
        )

        if not rows:
            return None

        record = rows[0]

        content = Path(
            record["file_path"]
        ).read_bytes()

        # Ensure the original file has not changed.
        if generate_file_hash(content) != record["file_hash"]:
            raise ValueError(
                "Document integrity check failed."
            )

        return {
            "filename": record["filename"],
            "content": content
        }


# Shared service for teammate integration.

@lru_cache(maxsize=1)
def get_service():

    return PolicyService()


def ingest_document(
    file,
    metadata=None,
    user_id=None,
    *,
    authorize_upload=None
):

    return get_service().ingest_document(
        file,
        metadata,
        user_id,
        authorize_upload=authorize_upload
    )


def retrieve(question, document_ids, k=TOP_K):

    return get_service().retrieve(
        question,
        document_ids,
        k
    )


def list_documents(document_ids):

    return get_service().list_documents(document_ids)


def get_chunk(chunk_id, document_ids):

    return get_service().get_chunk(
        chunk_id,
        document_ids
    )


def get_document(document_id, document_ids):

    return get_service().get_document(
        document_id,
        document_ids
    )


def get_policy_versions(family_id, document_ids):

    return get_service().get_policy_versions(
        family_id,
        document_ids
    )


def get_document_file(document_id, document_ids):

    return get_service().get_document_file(
        document_id,
        document_ids
    )
