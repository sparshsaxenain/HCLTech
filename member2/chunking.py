
from functools import lru_cache

from transformers import AutoTokenizer
from langchain_text_splitters import (
    RecursiveCharacterTextSplitter
)

from .config import (
    EMBEDDING_MODEL,
    CHUNK_SIZE,
    CHUNK_OVERLAP
)


@lru_cache(maxsize=1)
def get_tokenizer():

    return AutoTokenizer.from_pretrained(
        EMBEDDING_MODEL
    )


@lru_cache(maxsize=1)
def get_text_splitter():

    tokenizer = get_tokenizer()

    return RecursiveCharacterTextSplitter(

        chunk_size=CHUNK_SIZE,

        chunk_overlap=CHUNK_OVERLAP,

        length_function=lambda text: len(
             tokenizer.encode(
             text,
             add_special_tokens=False,
             truncation=False,
             verbose=False
            )
        ),

        separators=[
            "\n\n",
            "\n",
            ". ",
            " ",
            ""
        ]
    )


def create_chunks(documents):

    splitter = get_text_splitter()

    chunks = splitter.split_documents(documents)

    tokenizer = get_tokenizer()

    for index, chunk in enumerate(chunks):

        token_count = len(
            tokenizer.encode(
                chunk.page_content,
                add_special_tokens=True
            )
        )

        if token_count > 256:
            raise ValueError("Chunk exceeds model token limit.")

        chunk.metadata["chunk_index"] = index
        chunk.metadata["token_count"] = token_count

    return chunks
