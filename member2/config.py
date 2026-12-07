
from pathlib import Path

# Directory configuration
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

SEED_DIR = DATA_DIR / "seed_documents"
UPLOAD_DIR = DATA_DIR / "uploads"
CHROMA_DIR = DATA_DIR / "chroma"
SQLITE_PATH = DATA_DIR / "policy.db"

# File validation
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_FILE_SIZE = 20 * 1024 * 1024

# Embedding model
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# Chunking configuration (tokens)
CHUNK_SIZE = 220
CHUNK_OVERLAP = 35

# Vector database configuration
COLLECTION_NAME = "policy_chunks"
TOP_K = 5


import os

# Shared runtime configuration
SQLITE_PATH = Path(
    os.getenv("POLICY_SQLITE_PATH", str(SQLITE_PATH))
).resolve()

CHROMA_DIR = Path(
    os.getenv("POLICY_CHROMA_PATH", str(CHROMA_DIR))
).resolve()

UPLOAD_DIR = Path(
    os.getenv("POLICY_UPLOAD_PATH", str(UPLOAD_DIR))
).resolve()

# Supported metadata values
APPROVAL_STATUSES = {
    "approved", "draft", "superseded", "unknown"
}

VISIBILITY_LEVELS = {
    "public", "internal", "restricted"
}

CURRENT_STATUSES = {
    "current", "historical", "unknown"
}