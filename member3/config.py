
import os
from pathlib import Path
from functools import lru_cache

import runtime_config  # Load the shared environment before reading model settings.


# Load .env from member3 folder
BASE_DIR = Path(__file__).resolve().parent


# LLM configuration
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
LLM_MODEL = os.getenv("LLM_MODEL")

TEMPERATURE = 0
MAX_RETRIES = 2
MAX_CONTEXT_CHUNKS = 5


@lru_cache(maxsize=1)
def get_llm():
    """Return a reusable LLM instance."""

    if not GOOGLE_API_KEY:
        raise ValueError("GOOGLE_API_KEY is missing")

    if not LLM_MODEL:
        raise ValueError("LLM_MODEL is missing")

    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(
        model=LLM_MODEL,
        api_key=GOOGLE_API_KEY,
        temperature=TEMPERATURE,
        max_retries=MAX_RETRIES,
        timeout=120
    )


if __name__ == "__main__":
    llm = get_llm()

    response = llm.invoke(
        "Reply exactly: LLM connection successful"
    )

    print(response.text)
