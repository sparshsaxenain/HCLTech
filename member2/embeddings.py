
import re
from functools import lru_cache

from sentence_transformers import SentenceTransformer

from .config import EMBEDDING_MODEL


@lru_cache(maxsize=1)
def get_embedding_model():
    """Load the embedding model only once."""

    model = SentenceTransformer(
        EMBEDDING_MODEL,
        device="cpu"
    )

    return model


def normalize_text(text: str) -> str:
    """Remove unnecessary whitespace before embedding."""

    return re.sub(r"\s+", " ", text).strip()


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Convert multiple text passages into vectors."""

    if not texts:
        return []

    cleaned_texts = [
        normalize_text(text)
        for text in texts
    ]

    if any(not text for text in cleaned_texts):
        raise ValueError("Cannot embed empty text.")

    model = get_embedding_model()

    embeddings = model.encode(
        cleaned_texts,
        batch_size=32,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False
    )

    return embeddings.tolist()


def embed_query(question: str) -> list[float]:
    """Convert a user question into a vector."""

    if not question.strip():
        raise ValueError("Question cannot be empty.")

    return embed_texts([question])[0]
