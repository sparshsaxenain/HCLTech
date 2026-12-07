"""Shared paths and environment for all four application modules."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
# Explicit environment variables win; root .env takes precedence over legacy files.
for directory in (ROOT, ROOT / "member1", ROOT / "member3"):
    load_dotenv(directory / ".env", override=False)

DATA_DIR = ROOT / "data"
SQLITE_PATH = Path(os.getenv("POLICY_SQLITE_PATH", str(ROOT / "member1" / "policy.db"))).resolve()
CHROMA_DIR = Path(os.getenv("POLICY_CHROMA_PATH", str(DATA_DIR / "chroma"))).resolve()
UPLOAD_DIR = Path(os.getenv("POLICY_UPLOAD_PATH", str(DATA_DIR / "uploads"))).resolve()
