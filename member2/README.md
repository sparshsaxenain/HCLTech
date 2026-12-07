# Member 2 — Document Ingestion and Indexing

## 1. Project Overview

**Use Case 2: AI-Powered Policy Document Q&A and Compliance Evidence Assistant**

This module provides the document ingestion, processing, indexing and semantic retrieval foundation of the system.

It dynamically accepts PDF, DOCX and TXT policy documents, extracts their content and metadata, generates embeddings and stores searchable policy passages in ChromaDB.

SQLite maintains document metadata, version information, visibility, indexing status and document integrity records.

## 2. Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.11 | Backend implementation |
| PyMuPDF | PDF text extraction and page references |
| python-docx | DOCX paragraph, heading and table extraction |
| LangChain | Document representation and recursive chunking |
| Transformers | Tokenization and token counting |
| Sentence Transformers | Local embedding generation |
| all-MiniLM-L6-v2 | 384-dimensional semantic embeddings |
| ChromaDB | Persistent vector indexing and similarity search |
| SQLite | Document registry and version management |
| SHA-256 | Duplicate detection and document integrity verification |

## 3. Ingestion Architecture

```mermaid
flowchart TD
    A[Policy Document Upload] --> B[File Validation]
    B --> C[SHA-256 Hash Generation]
    C --> D[Text and Source Extraction]
    D --> E[Policy Metadata Extraction]
    E --> F[SQLite Duplicate Check and Registration]
    F --> G[Preserve Original Document]
    G --> H[Token-Aware Chunking]
    H --> I[MiniLM Embedding Generation]
    I --> J[Persistent ChromaDB Indexing]
    J --> K[Update SQLite Status to Indexed]
    K --> L[Available for Authorized Retrieval]
```

## 4. Project Structure

```text
member2/
├── __init__.py
├── .gitignore
├── config.py
├── parsers.py
├── chunking.py
├── embeddings.py
├── vector_store.py
├── metadata.py
├── document_registry.py
├── ingestion.py
├── seed_documents.py
├── test_phase1.py
├── test_phase2.py
├── test_phase3.py
├── requirements.txt
├── README.md
└── data/
    ├── seed_documents/
    ├── uploads/
    ├── chroma/
    └── policy.db
```

Runtime databases and uploaded documents are excluded from version control.

## 5. Chunking Strategy

The system uses LangChain's RecursiveCharacterTextSplitter with the MiniLM tokenizer.

- Target chunk size: 220 tokens
- Target chunk overlap: 35 tokens
- Maximum validated input length: 256 tokens
- Page-wise PDF extraction
- Heuristic section-aware splitting
- Source metadata preservation

Chunk overlap helps retain context across passage boundaries. Token-aware splitting reduces the risk of embedding input truncation.

PDF page numbers are preserved. DOCX and TXT documents use detected sections and passage identifiers instead of invented page numbers.

## 6. Retrieval Design

The pretrained all-MiniLM-L6-v2 model converts document passages and user queries into normalized 384-dimensional embeddings.

ChromaDB performs cosine-distance similarity search.

- Default retrieval: Top 5 passages
- Lower cosine distance indicates greater vector similarity.
- Original passage text is retained for citations.
- Retrieval is restricted to authorized, successfully indexed document IDs.
- Empty authorized document lists return no results.
- Exact citation lookup is supported through chunk IDs.

Cosine distance is not interpreted as a probability of answer correctness.

## 7. Document Metadata and Version Handling

Each registered document includes:

- Unique document ID
- Policy identifier
- Policy family ID
- Document title
- Organization
- Version
- Effective date
- Approval status
- Current status
- Visibility
- SHA-256 file hash
- Indexing status

Policy revisions are grouped using organization and policy identifier where available.

Older versions are preserved rather than overwritten. Missing or unverified metadata is marked as unknown.

Automatic metadata extraction can be supplemented with administrator-confirmed values.

Current-version selection, conflict reasoning and clause comparison are handled by the RAG layer using this metadata.

## 8. Installation and Setup

Execute the following commands from the repository root.

```powershell
conda create -n policy-rag python=3.11 -y
conda activate policy-rag
python -m pip install -r member2/requirements.txt
```

If a suitable environment already exists, reuse it instead of creating another one.

The MiniLM model is downloaded automatically on first use. No embedding API key is required.

### Download Original Policy Documents

Create the seed document directory:

```powershell
New-Item -ItemType Directory -Force member2/data/seed_documents
```

Download the original University of Tennessee Travel Policy:

```powershell
Invoke-WebRequest -Uri "https://policy.tennessee.edu/wp-content/uploads/FI0705-Travel_Policy.pdf" -OutFile "member2/data/seed_documents/travel_policy.pdf"
```

Download the original General Travel Procedures:

```powershell
Invoke-WebRequest -Uri "https://policy.tennessee.edu/wp-content/uploads/FI0705-UTSA-General-Travel-Procedures-1.pdf" -OutFile "member2/data/seed_documents/travel_procedures.pdf"
```

These are authentic organizational policy documents published by the University of Tennessee.

They are related documents, not two revisions of the same policy.

### Initialize Application Database

```powershell
python -m member2.seed_documents
```

This creates the application SQLite registry, persistent ChromaDB collection and preserved original document storage.

Running the seed script again detects duplicate documents.

## 9. Integration Interfaces

All public integration functions are available through `member2.ingestion`.

```python
from member2.ingestion import (
    ingest_document,
    retrieve,
    list_documents,
    get_document,
    get_chunk,
    get_policy_versions,
    get_document_file
)
```

| Function | Purpose |
|---|---|
| ingest_document(file, metadata, user_id, authorize_upload=...) | Validate, register and index a document |
| retrieve(question, document_ids, k=5) | Retrieve relevant policy passages |
| list_documents(document_ids) | List authorized indexed documents |
| get_document(document_id, document_ids) | Retrieve document metadata |
| get_chunk(chunk_id, document_ids) | Retrieve exact citation evidence |
| get_policy_versions(family_id, document_ids) | List authorized policy revisions |
| get_document_file(document_id, document_ids) | Retrieve the original document with integrity verification |

### Frontend Integration

Member 1 can pass Streamlit UploadedFile objects directly to the ingestion function along with confirmed metadata and authenticated user information.

### RAG Integration

Member 3 uses retrieve() to obtain original passages, cosine distances and citation metadata.

### Governance Integration

Member 4 provides trusted upload authorization and authorized document IDs.

The SQLite registry table is named `policy_documents`.

Shared storage paths can be configured using:

- POLICY_SQLITE_PATH
- POLICY_CHROMA_PATH
- POLICY_UPLOAD_PATH

## 10. Security Assumptions

- Uploads require a trusted backend authorization function.
- Document visibility defaults to restricted.
- Retrieval requires authorized document IDs.
- Pending and failed documents are excluded from service-level retrieval.
- Citation lookup and original document access are filtered.
- Original document integrity is verified using SHA-256.
- SQLite queries use parameterized values.
- Runtime databases, uploaded documents and environment files are excluded from Git.
- Only approved public, synthetic or de-identified documents should be used.

The standalone seed and test authorizers are for local development only. They must not replace real application authorization.

Full authentication, access enforcement and audit security depend on integration with Member 4.

## 11. Testing Commands

Run from the repository root:

```powershell
python -m member2.test_phase1
python -m member2.test_phase1 member2/data/seed_documents/travel_procedures.pdf
python -m member2.test_phase2
python -m member2.test_phase2 --query-only
python -m member2.test_phase3
```

## 12. Implementation and Evaluation Results

### Phase 1 — Document Processing

- Successfully processed two authentic University of Tennessee policy PDFs.
- Successfully tested PDF, DOCX and TXT formats.
- Extracted 77,798 characters from the two original policies.
- Generated 110 chunks using token-aware recursive splitting.
- Preserved PDF page numbers and detected section metadata.

### Phase 2 — Embeddings and Indexing

- Generated 384-dimensional MiniLM embeddings.
- Successfully indexed 110 policy chunks in persistent ChromaDB.
- Verified semantic retrieval and document-level filtering.
- Verified retrieval after restarting Python.

### Phase 3 — Complete Ingestion

All 11 standalone test categories passed:

- Original policy metadata extraction
- Duplicate detection
- Preliminary retrieval Hit@5
- Policy version preservation
- Version-specific retrieval
- Citation lookup and filtering
- Unknown metadata handling
- Invalid file handling
- Access control contract
- Original file integrity verification
- Indexing failure recovery

### Application Database

| Metric | Result |
|---|---|
| Registered documents | 2 |
| Indexed chunks | 110 |
| Embedding dimensions | 384 |
| Phase 3 test categories passed | 11/11 |
| Preliminary retrieval Hit@5 | 2/2 |
| Duplicate ingestion | Successfully prevented |
| Database persistence | Verified |

### Original Policy Metadata

| Document | Version | Effective Date | Chunks |
|---|---|---|---|
| FI0705 - Travel | 34 | 2023-06-01 | 17 |
| FI0705-UTSA General Travel Procedures | 2 | 2025-12-09 | 93 |

Approval and current status remain unknown because they have not been independently established for these document copies.

## 13. Evaluation Limitations and Failure Analysis

- The preliminary keyword-based retrieval Hit@5 test achieved 2/2 hits. This is a smoke test, not a comprehensive retrieval accuracy benchmark.
- For one airfare query, the directly answerable passage ranked second, demonstrating the importance of retrieving multiple passages.
- Heading detection is heuristic, and some sections are marked unknown.
- Scanned PDFs require OCR, which is outside the current MVP.
- Advanced document layout and PDF table recognition are outside the current scope.
- Metadata extraction may require administrator confirmation.
- Clauses crossing page or chunk boundaries may require additional retrieved passages.
- Cross-database failure recovery is best-effort rather than fully transactional.
- Actual user authorization, automated version selection, answer grounding, conflict detection, abstention and audit security require integrated system testing.

## 14. Functional Requirement Contributions

| Requirement | Module Contribution |
|---|---|
| FR-01 | Multi-format document ingestion and metadata extraction |
| FR-02 | Token-aware chunking, indexing and semantic retrieval |
| FR-03 | Original evidence and citation references |
| FR-04 | Policy version metadata and historical version preservation |
| FR-05 | Independent retrieval from selected policy versions |
| FR-06 | Evidence retrieval for downstream abstention logic |
| FR-07 | Document-level retrieval and citation filtering |
| FR-08 | Stable evidence identifiers and document integrity |
| FR-09 | Preliminary retrieval evaluation and functional testing |

## 15. Conclusion

The Member 2 module provides a persistent, document-agnostic, version-preserving and traceable policy knowledge base.

It has successfully passed standalone implementation tests and is ready for integration with the Streamlit frontend, RAG engine and governance modules.

The system is intended to provide document-grounded information, not binding legal or compliance approval.