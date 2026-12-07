FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    POLICY_SQLITE_PATH=/app/data/policy.db \
    POLICY_CHROMA_PATH=/app/data/chroma \
    POLICY_UPLOAD_PATH=/app/data/uploads \
    HF_HOME=/app/model-cache

WORKDIR /app

# CPU-only PyTorch avoids installing CUDA libraries for local policy embeddings.
COPY requirements.txt ./
RUN python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch>=2.2' \
    && python -m pip install -r requirements.txt

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --create-home app \
    && mkdir -p /app/data /app/model-cache \
    && chown -R app:app /app

COPY --chown=app:app . .
USER app

EXPOSE 8000 8501

CMD ["python", "-m", "uvicorn", "member1.main:app", "--host", "0.0.0.0", "--port", "8000"]
