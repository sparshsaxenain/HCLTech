
import sqlite3
from contextlib import closing
from pathlib import Path

from .config import SQLITE_PATH


class DocumentRegistry:

    def __init__(self, db_path=SQLITE_PATH):

        self.db_path = Path(db_path)

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.initialize()


    def connect(self):

        conn = sqlite3.connect(
            str(self.db_path),
            timeout=15
        )

        conn.row_factory = sqlite3.Row

        conn.execute("PRAGMA foreign_keys = ON")

        return conn


    def initialize(self):

        with closing(self.connect()) as conn, conn:

            conn.execute("PRAGMA journal_mode = WAL")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS policy_documents (

                    document_id TEXT PRIMARY KEY,
                    policy_id TEXT NOT NULL COLLATE NOCASE,
                    family_id TEXT NOT NULL,

                    title TEXT NOT NULL,
                    title_source TEXT NOT NULL,
                    organization TEXT NOT NULL COLLATE NOCASE,
                    version TEXT NOT NULL,

                    effective_date TEXT NOT NULL,
                    effective_date_raw TEXT NOT NULL,
                    approval_status TEXT NOT NULL,
                    current_status TEXT NOT NULL,

                    visibility TEXT NOT NULL,

                    filename TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    file_hash TEXT NOT NULL,

                    uploaded_by TEXT NOT NULL,

                    index_status TEXT NOT NULL
                        CHECK(index_status IN (
                            'pending', 'indexed', 'failed'
                        )),

                    chunk_count INTEGER DEFAULT 0,

                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS
                    unique_active_policy_file
                ON policy_documents (
                    organization,
                    policy_id,
                    file_hash
                )
                WHERE index_status IN (
                    'pending', 'indexed'
                )
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS
                    policy_family_index
                ON policy_documents (family_id)
            """)


    def reserve_document(self, record):
        """Atomically check duplicates and reserve an ID."""

        with closing(self.connect()) as conn, conn:

            conn.execute("BEGIN IMMEDIATE")

            existing = conn.execute("""
                SELECT document_id, index_status
                FROM policy_documents

                WHERE organization = ?
                AND policy_id = ?
                AND file_hash = ?
                AND index_status IN ('pending', 'indexed')
            """, (
                record["organization"],
                record["policy_id"],
                record["file_hash"]
            )).fetchone()

            if existing:
                return dict(existing)

            conn.execute("""
                INSERT INTO policy_documents (

                    document_id, policy_id, family_id,
                    title, title_source, organization,
                    version, effective_date,
                    effective_date_raw, approval_status,
                    current_status, visibility,

                    filename, file_path, file_hash,
                    uploaded_by, index_status

                ) VALUES (

                    :document_id, :policy_id, :family_id,
                    :title, :title_source, :organization,
                    :version, :effective_date,
                    :effective_date_raw, :approval_status,
                    :current_status, :visibility,

                    :filename, :file_path, :file_hash,
                    :uploaded_by, 'pending'

                )
            """, record)

            return None


    def update_status(
        self,
        document_id,
        status,
        chunk_count=0
    ):

        if status not in {"pending", "indexed", "failed"}:
            raise ValueError("Invalid indexing status.")

        with closing(self.connect()) as conn, conn:

            conn.execute("""
                UPDATE policy_documents

                SET index_status = ?,
                    chunk_count = ?

                WHERE document_id = ?
            """, (
                status,
                chunk_count,
                document_id
            ))


    def list_indexed(self, document_ids=None):
        """Internal registry access for backend services."""

        query = """
            SELECT *
            FROM policy_documents
            WHERE index_status = 'indexed'
        """

        params = []

        if document_ids is not None:

            if not document_ids:
                return []

            placeholders = ",".join(
                "?" for _ in document_ids
            )

            query += f"""
                AND document_id IN ({placeholders})
            """

            params.extend(document_ids)

        query += " ORDER BY created_at DESC"

        with closing(self.connect()) as conn:

            rows = conn.execute(
                query,
                params
            ).fetchall()

            return [dict(row) for row in rows]
