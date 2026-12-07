
from pathlib import Path

import chromadb

from .config import (
    CHROMA_DIR,
    COLLECTION_NAME,
    TOP_K
)

from .embeddings import (
    embed_texts,
    embed_query
)


class VectorStore:

    def __init__(self, db_path=CHROMA_DIR):
        """Initialize persistent ChromaDB storage."""

        self.db_path = Path(db_path)

        self.db_path.mkdir(
            parents=True,
            exist_ok=True
        )

        self.client = chromadb.PersistentClient(
            path=str(self.db_path)
        )

        self.collection = (
            self.client.get_or_create_collection(
                name=COLLECTION_NAME,
                embedding_function=None,
                configuration={
                    "hnsw": {
                        "space": "cosine"
                    }
                }
            )
        )


    # ------------------------------------------
    # 1. Document indexing
    # ------------------------------------------

    def index_chunks(
        self,
        document_id,
        chunks,
        document_metadata=None
    ):
        """Generate and store embeddings for one document."""

        if not document_id:
            raise ValueError("Document ID is required.")

        if not chunks:
            raise ValueError("No chunks available.")

        texts = []
        metadatas = []
        ids = []

        for index, chunk in enumerate(chunks):

            chunk_id = f"{document_id}_chunk_{index}"

            metadata = {
                **(document_metadata or {}),
                **chunk.metadata,
                "document_id": document_id,
                "chunk_id": chunk_id
            }

            # Keep Chroma-compatible metadata values.
            metadata = {
                key: value
                for key, value in metadata.items()
                if isinstance(
                    value,
                    (str, int, float, bool)
                )
            }

            texts.append(chunk.page_content)
            metadatas.append(metadata)
            ids.append(chunk_id)

        embeddings = embed_texts(texts)

        self.collection.upsert(
            ids=ids,
            documents=texts,
            embeddings=embeddings,
            metadatas=metadatas
        )

        return len(ids)


    # ------------------------------------------
    # 2. Semantic retrieval
    # ------------------------------------------

    def retrieve(
        self,
        question,
        document_ids,
        k=TOP_K
    ):
        """Retrieve relevant chunks from allowed documents."""

        # Fail closed when no documents are authorized.
        if not document_ids:
            return []

        if k <= 0:
            return []

        if self.collection.count() == 0:
            return []

        document_ids = list(
            dict.fromkeys(document_ids)
        )

        query_embedding = embed_query(question)

        results = self.collection.query(

            query_embeddings=[query_embedding],

            n_results=min(
                k,
                self.collection.count()
            ),

            where={
                "document_id": {
                    "$in": document_ids
                }
            },

            include=[
                "documents",
                "metadatas",
                "distances"
            ]
        )

        passages = []

        for text, metadata, distance in zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0]
        ):

            passages.append({
                "text": text,
                "metadata": metadata,
                "distance": float(distance)
            })

        return passages


    # ------------------------------------------
    # 3. Exact citation lookup (NEW - Phase 3)
    # ------------------------------------------

    def get_chunk(self, chunk_id, document_ids):
        """Retrieve one exact chunk from allowed documents."""

        if not document_ids:
            return None

        result = self.collection.get(

            ids=[chunk_id],

            where={
                "document_id": {
                    "$in": list(document_ids)
                }
            },

            include=[
                "documents",
                "metadatas"
            ]
        )

        if not result["ids"]:
            return None

        return {
            "text": result["documents"][0],
            "metadata": result["metadatas"][0]
        }


    # ------------------------------------------
    # 4. Count indexed chunks
    # ------------------------------------------

    def count(self):
        """Return the total indexed chunks."""

        return self.collection.count()


    # ------------------------------------------
    # 5. Document deletion and failure cleanup
    # ------------------------------------------

    def delete_document(self, document_id):
        """Remove chunks belonging to one document."""

        if not document_id:
            raise ValueError("Document ID is required.")

        self.collection.delete(
            where={
                "document_id": document_id
            }
        )

