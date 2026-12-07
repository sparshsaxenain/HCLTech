
import hashlib
import re
from pathlib import Path



# ==========================================
# PROJECT CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "chroma_db"

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
COLLECTION_NAME = "policy_documents"

# Temporary threshold for sample data
MAX_DISTANCE = 0.8


# ==========================================
# LOAD EMBEDDING MODEL
# ==========================================



# ==========================================
# CONNECT TO CHROMADB
# ==========================================

def get_vector_store():
    # Legacy demo store; the application uses member2's shared store.
    from langchain_huggingface import HuggingFaceEmbeddings
    from langchain_chroma import Chroma
    embedding_model = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embedding_model,
        persist_directory=str(DB_PATH)
    )


# ==========================================
# GENERATE STABLE CHUNK ID
# ==========================================

def generate_chunk_id(document):

    unique_text = (
        document.metadata.get("document_name", "")
        + document.metadata.get("version", "")
        + document.metadata.get("section", "")
        + document.page_content
    )

    return hashlib.md5(unique_text.encode()).hexdigest()


# ==========================================
# STORE POLICY CHUNKS
# ==========================================

def add_policy_chunks(chunks):

    vector_store = get_vector_store()

    chunk_ids = [
        generate_chunk_id(document)
        for document in chunks
    ]

    vector_store.add_documents(
        documents=chunks,
        ids=chunk_ids
    )

    print(f"Successfully stored/updated {len(chunks)} chunks.")

    return vector_store


# ==========================================
# COMPARE POLICY VERSION NUMBERS
# ==========================================

def version_key(version):

    numbers = re.findall(r"\d+", str(version))

    if not numbers:
        return None

    return tuple(int(number) for number in numbers)


# ==========================================
# CHECK USER ACCESS
# ==========================================

def get_access_filter(user_role):

    if user_role == "employee":

        return {
            "access_level": "public"
        }

    elif user_role == "hr":

        return {
            "access_level": {
                "$in": ["public", "hr"]
            }
        }

    else:

        raise ValueError(
            "Invalid user role. Use 'employee' or 'hr'."
        )


# ==========================================
# FIND LATEST APPROVED POLICY VERSIONS
# ==========================================


def get_latest_approved_versions(vector_store, user_role):

    access_filter = get_access_filter(user_role)

    # Read metadata of accessible policy chunks
    stored_data = vector_store._collection.get(
        where=access_filter,
        include=["metadatas"]
    )

    # Store all version information for each policy
    policy_versions = {}

    for metadata in stored_data["metadatas"]:

        document_name = metadata.get("document_name")
        version = metadata.get("version")
        status = metadata.get("status")

        if not document_name:
            print("Warning: Policy has no document name.")
            continue

        if document_name not in policy_versions:
            policy_versions[document_name] = {
                "versions": {},
                "invalid": False
            }

        policy = policy_versions[document_name]

        # Check required metadata
        if not version or not status:
            policy["invalid"] = True
            continue

        status = str(status).strip().lower()

        # Check whether status is valid
        if status not in ["approved", "superseded", "draft"]:
            policy["invalid"] = True
            continue

        # Check whether version number is valid
        if version_key(version) is None:
            policy["invalid"] = True
            continue

        # Keep track of statuses associated with each version
        if version not in policy["versions"]:
            policy["versions"][version] = set()

        policy["versions"][version].add(status)

    latest_versions = {}

    # Validate every policy
    for document_name, policy in policy_versions.items():

        if policy["invalid"]:
            print(
                f"WARNING: {document_name} has missing or unknown "
                "metadata. Skipping this policy."
            )
            continue

        approved_versions = []

        # Check for conflicting statuses within a version
        status_conflict = False

        for version, statuses in policy["versions"].items():

            if len(statuses) > 1:
                status_conflict = True
                break

            if "approved" in statuses:
                approved_versions.append(version)

        if status_conflict:
            print(
                f"CONFLICT: {document_name} has inconsistent "
                "statuses for the same version. Skipping this policy."
            )
            continue

        # Check whether any version is approved
        if len(approved_versions) == 0:
            print(
                f"WARNING: {document_name} has no approved version. "
                "Skipping this policy."
            )
            continue

        # Do not guess when multiple versions are approved
        if len(approved_versions) > 1:
            print(
                f"CONFLICT: {document_name} has multiple approved "
                f"versions: {approved_versions}. Skipping this policy."
            )
            continue

        # Exactly one approved version is available
        latest_versions[document_name] = approved_versions[0]

    return latest_versions



# ==========================================
# RETRIEVE RELEVANT POLICY CHUNKS
# ==========================================


def retrieve_chunks(
    question,
    user_role="employee",
    top_k=3,
    max_distance=MAX_DISTANCE
):

    vector_store = get_vector_store()

    # Step 1: Check user access
    access_filter = get_access_filter(user_role)

    # Step 2: Find latest approved policy versions
    latest_versions = get_latest_approved_versions(
        vector_store,
        user_role
    )

    if not latest_versions:
        print("No eligible approved policy versions found.")
        return []

    # Step 3: Common conditions for every search
    common_conditions = [
        access_filter,
        {"status": "approved"}
    ]

    # Step 4: Build the version filter
    if len(latest_versions) == 1:

        # Only one policy is available
        document_name, version = next(iter(latest_versions.items()))

        search_filter = {
            "$and": common_conditions + [
                {"document_name": document_name},
                {"version": version}
            ]
        }

    else:

        # Multiple policies are available
        version_conditions = []

        for document_name, version in latest_versions.items():

            version_conditions.append({
                "$and": [
                    {"document_name": document_name},
                    {"version": version}
                ]
            })

        search_filter = {
            "$and": common_conditions + [
                {"$or": version_conditions}
            ]
        }

    # Step 5: Search ChromaDB
    results = vector_store.similarity_search_with_score(
        query=question,
        k=top_k,
        filter=search_filter
    )

    # Step 6: Apply distance threshold
    retrieved_chunks = []

    for document, distance in results:

        if distance > max_distance:
            continue

        retrieved_chunks.append({
            "text": document.page_content,
            "metadata": document.metadata,
            "distance": float(distance)
        })

    return retrieved_chunks


def select_approved_documents(documents):
    """Conservative version selection over authorized registry rows."""
    families = {}
    for document in documents:
        families.setdefault(document["family_id"], []).append(document)
    selected, warnings = [], []
    for revisions in families.values():
        title = revisions[0]["title"]
        invalid = any(
            row["approval_status"] not in {"approved", "draft", "superseded"}
            or version_key(row["version"]) is None
            for row in revisions
        )
        approved = [row for row in revisions if row["approval_status"] == "approved"]
        statuses = {}
        for row in revisions:
            statuses.setdefault(row["version"], set()).add(row["approval_status"])
        invalid = invalid or any(len(values) > 1 for values in statuses.values())
        if invalid:
            warnings.append(f"{title}: incomplete version metadata; excluded from Q&A.")
        elif len(approved) != 1:
            warnings.append(f"{title}: expected one approved revision, found {len(approved)}; excluded from Q&A.")
        else:
            selected.append(approved[0]["document_id"])
    return selected, warnings
