
from pathlib import Path
from runtime_config import SQLITE_PATH, CHROMA_DIR, UPLOAD_DIR

# Directory configuration
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

SEED_DIR = DATA_DIR / "seed_documents"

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
