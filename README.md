# PolicyAssist AI

The four members' work runs as one application:

- `member1`: FastAPI authentication, Streamlit UI, history, feedback and audit logs.
- `member2`: PDF/DOCX/TXT parsing, chunking, embeddings, Chroma index and document registry.
- `member3`: grounded Gemini answers and comparisons with verified citations.
- `member4`: approved-version selection and retrieval evaluation.

## Run locally

Use Python 3.12 and run these commands from the repository root. On Windows:

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GOOGLE_API_KEY` and `LLM_MODEL` in `.env` to your Gemini credentials and model:

```dotenv
GOOGLE_API_KEY=your_gemini_api_key
LLM_MODEL=your_gemini_model_name
```

You can also use your existing `member1/.env` for local development. Restart the
backend after changing the key or model. Do not overwrite an existing `.env` when
copying the example.

Existing environment variables take precedence. For compatibility, missing values
are also loaded from `member1/.env` and `member3/.env`; secrets are never copied.

Start the backend and UI in separate terminals:

```powershell
.venv/Scripts/python.exe -m uvicorn member1.main:app --reload
```

```powershell
.venv/Scripts/python.exe -m streamlit run member1/ui.py
```

Open the Streamlit URL printed in the terminal. API documentation is at
`http://localhost:8000/docs`. Local demo accounts are `admin / admin123`,
`employee / employee123`, and `auditor / auditor123`.

Upload policies as admin, using the same organization and policy ID for revisions
of the same policy. Supply a numeric version and approval status. The first upload
downloads the MiniLM embedding model and tokenizer, so it may take longer.
PDFs must contain selectable text; OCR is not included.

Q&A only considers a family with exactly one approved revision and valid version
metadata. Multiple approved revisions, missing metadata, and families without an
approved revision are excluded. Comparison explicitly retrieves the two selected
versions, including historical or draft versions. Every retrieval is filtered by
the signed-in user's authorized document IDs before vector search. Employees can
read public/internal documents; admins and auditors can also read restricted ones.

## Run with Docker

Install Docker with Linux container support and Docker Compose. Run commands from
the repository root. One Python 3.12 image runs as two services: the FastAPI backend
on port 8000 and Streamlit on port 8501. The image uses CPU-only PyTorch.

Create a root `.env` from `.env.example` if you do not already have one, and set
`GOOGLE_API_KEY` and `LLM_MODEL` as shown above. Alternatively, use the existing
`member1/.env` by setting this in your PowerShell terminal before running Compose:

```powershell
$env:POLICY_ENV_FILE = "member1/.env"
```

Build and start both services:

```powershell
docker compose up --build -d
docker compose ps
docker compose logs -f api ui
```

Open **http://localhost:8501** for the application or **http://localhost:8000/docs**
for the API. Use the demo accounts listed above. The UI waits for the backend's
health check and connects to `http://api:8000` inside Docker. Ports are bound to
the local machine. The first build downloads Python dependencies; the first upload
downloads the embedding model. Both require internet access, as do Gemini calls.

SQLite, the vector index and uploaded files persist in the `policy-data` named
volume. The downloaded embedding model persists in `model-cache`. Containers start
with a fresh database; your local `member1/policy.db` is not copied into the image.
Secrets, local databases, uploads and the virtual environment are excluded by
`.dockerignore`. Compose injects the chosen environment file into the API at runtime.
Container storage paths override any Windows paths in that file.

Stop the services while retaining data:

```powershell
docker compose down
```

After editing credentials, recreate the API to load them:

```powershell
docker compose up -d --force-recreate api
```

For an API-only container without Compose:

```powershell
docker build -t policyassist:local .
docker run --rm --name policyassist-api --env-file member1/.env -e POLICY_SQLITE_PATH=/app/data/policy.db -e POLICY_CHROMA_PATH=/app/data/chroma -e POLICY_UPLOAD_PATH=/app/data/uploads -p 127.0.0.1:8000:8000 -v policyassist-data:/app/data -v policyassist-models:/app/model-cache policyassist:local
```

Replace `member1/.env` with `.env` if that is where you configured Gemini. To use an
evaluation dataset in Docker, mount its JSON file into the API container and set
`POLICY_EVALUATION_DATASET` to its container path.

## Shared storage

The default SQLite database is `member1/policy.db`, preserving existing users and
history. Ingestion adds its registry tables to that database. Chroma and original
uploads are stored under `data/chroma` and `data/uploads`. Override these paths
with the variables shown in `.env.example`, before starting the application.

Earlier standalone `member2/data` and `member4/chroma_db` stores are not silently
merged: re-upload their original documents through the admin page to register them
with authoritative access metadata. The legacy member4 demos remain separate and
are not executed on import. They require `langchain-chroma` and
`langchain-huggingface` if run separately.

## Evaluation and tests

```powershell
.venv/Scripts/python.exe -m pytest -q
```

Integration tests use temporary SQLite/Chroma storage, deterministic embeddings and
a fake model. They exercise ingestion, authorization before retrieval, version
selection, comparison, citations, history, audit, feedback and model failure.
They do not call Gemini or modify the application's stored documents.

The audit dashboard's evaluation tab runs member4 retrieval metrics against a JSON
file configured by `POLICY_EVALUATION_DATASET`. Use actual IDs from indexed evidence:

```json
[
  {
    "question": "When are travel claims due?",
    "document_ids": ["actual-document-id"],
    "relevant_chunk_ids": ["actual-document-id_chunk_0"]
  }
]
```

Only cases whose source documents are authorized for the viewer are evaluated.
Without this dataset the endpoint reports `not_evaluated`. Answer-quality metrics
remain `null` because retrieval scores alone do not establish answer correctness.
Member3's standalone evaluation dataset is a separate model test using fixture
passages, not a measurement of the uploaded corpus.
