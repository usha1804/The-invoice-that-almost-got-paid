import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

DB_PATH = Path(__file__).resolve().parents[1] / "smartdocs.db"


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS invoices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                file_hash TEXT NOT NULL,
                extraction_method TEXT NOT NULL DEFAULT 'unknown',
                extraction_error_category TEXT,
                extracted_json TEXT NOT NULL,
                original_extracted_json TEXT,
                warnings_json TEXT NOT NULL,
                duplicate_status TEXT NOT NULL,
                duplicate_candidates_json TEXT NOT NULL,
                review_status TEXT NOT NULL,
                review_notes TEXT NOT NULL DEFAULT '',
                reviewed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(invoices)").fetchall()
        }
        if "extraction_method" not in columns:
            conn.execute(
                "ALTER TABLE invoices ADD COLUMN extraction_method TEXT NOT NULL DEFAULT 'unknown'"
            )
        if "extraction_error_category" not in columns:
            conn.execute(
                "ALTER TABLE invoices ADD COLUMN extraction_error_category TEXT"
            )
        if "original_extracted_json" not in columns:
            conn.execute("ALTER TABLE invoices ADD COLUMN original_extracted_json TEXT")
        conn.execute(
            """
            UPDATE invoices
            SET original_extracted_json = extracted_json
            WHERE original_extracted_json IS NULL OR trim(original_extracted_json) = ''
            """
        )
        conn.execute(
            """
            UPDATE invoices
            SET extraction_method = CASE
                WHEN lower(trim(COALESCE(extraction_method, ''))) = 'gemini'
                    THEN 'gemini'
                WHEN lower(trim(COALESCE(extraction_method, '')))
                    LIKE 'deterministic-fallback%'
                    THEN 'deterministic-fallback'
                WHEN lower(trim(COALESCE(extraction_method, ''))) IN (
                    'pymupdf', 'tesseract', 'pymupdf+tesseract'
                ) THEN 'deterministic-fallback'
                ELSE 'unknown'
            END
            WHERE extraction_method IS NULL
                OR lower(trim(extraction_method)) NOT IN (
                    'gemini', 'deterministic-fallback', 'unknown'
                )
                OR lower(trim(extraction_method)) LIKE 'deterministic-fallback%'
                OR lower(trim(extraction_method)) IN (
                    'pymupdf', 'tesseract', 'pymupdf+tesseract'
                )
                OR extraction_method != lower(trim(extraction_method))
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_invoice_hash ON invoices(file_hash)")
    from .duplicates import reconcile_duplicate_records
    reconcile_duplicate_records()


def create_invoice(
    original_filename: str,
    stored_filename: str,
    file_hash: str,
    extraction_method: str,
    extracted: dict,
    warnings: list[dict],
    duplicate_status: str,
    duplicate_candidates: list[dict],
    review_status: str,
    extraction_error_category: Optional[str] = None,
) -> int:
    with connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO invoices (
                original_filename, stored_filename, file_hash, extraction_method,
                extraction_error_category, extracted_json, original_extracted_json,
                warnings_json, duplicate_status,
                duplicate_candidates_json, review_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                original_filename,
                stored_filename,
                file_hash,
                extraction_method,
                extraction_error_category,
                json.dumps(extracted),
                json.dumps(extracted),
                json.dumps(warnings),
                duplicate_status,
                json.dumps(duplicate_candidates),
                review_status,
            ),
        )
        return int(cursor.lastrowid)


def create_processing_invoice(
    original_filename: str,
    stored_filename: str,
    file_hash: str,
) -> int:
    with connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO invoices (
                original_filename, stored_filename, file_hash, extraction_method,
                extraction_error_category, extracted_json, original_extracted_json,
                warnings_json, duplicate_status, duplicate_candidates_json,
                review_status
            ) VALUES (?, ?, ?, 'processing', NULL, '{}', NULL, '[]',
                      'no_duplicate', '[]', 'PROCESSING')
            """,
            (original_filename, stored_filename, file_hash),
        )
        return int(cursor.lastrowid)


def has_processing_file_hash(file_hash: str) -> bool:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT 1 FROM invoices
            WHERE file_hash = ? AND extraction_method = 'processing'
            LIMIT 1
            """,
            (file_hash,),
        ).fetchone()
        return row is not None


def mark_invoice_processing(invoice_id: int) -> bool:
    with connect() as conn:
        cursor = conn.execute(
            """
            UPDATE invoices
            SET extraction_method = 'processing',
                extraction_error_category = NULL,
                extracted_json = '{}',
                original_extracted_json = NULL,
                warnings_json = '[]',
                duplicate_status = 'no_duplicate',
                duplicate_candidates_json = '[]',
                review_status = 'PROCESSING',
                reviewed = 0
            WHERE id = ? AND extraction_method IN ('failed', 'processing')
            """,
            (invoice_id,),
        )
        return cursor.rowcount == 1


def save_invoice_extraction(
    invoice_id: int,
    extracted: dict,
    warnings: list[dict],
    review_status: str,
) -> bool:
    serialized = json.dumps(extracted)
    with connect() as conn:
        cursor = conn.execute(
            """
            UPDATE invoices
            SET extraction_method = 'gemini',
                extraction_error_category = NULL,
                extracted_json = ?,
                original_extracted_json = ?,
                warnings_json = ?,
                duplicate_status = 'no_duplicate',
                duplicate_candidates_json = '[]',
                review_status = ?
            WHERE id = ? AND extraction_method = 'processing'
            """,
            (serialized, serialized, json.dumps(warnings), review_status, invoice_id),
        )
        return cursor.rowcount == 1


def fail_invoice_extraction(invoice_id: int, error_category: str) -> bool:
    with connect() as conn:
        cursor = conn.execute(
            """
            UPDATE invoices
            SET extraction_method = 'failed',
                extraction_error_category = ?,
                extracted_json = '{}',
                original_extracted_json = NULL,
                warnings_json = '[]',
                duplicate_status = 'no_duplicate',
                duplicate_candidates_json = '[]',
                review_status = 'AI EXTRACTION FAILED',
                reviewed = 0
            WHERE id = ? AND extraction_method = 'processing'
            """,
            (error_category, invoice_id),
        )
        return cursor.rowcount == 1


def get_invoice(invoice_id: int) -> Optional[dict]:
    with connect() as conn:
        row = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
        return dict(row) if row else None


def list_invoices() -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM invoices ORDER BY created_at DESC, id DESC").fetchall()
        return [dict(row) for row in rows]


def list_invoices_chronological() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM invoices ORDER BY created_at ASC, id ASC"
        ).fetchall()
        return [dict(row) for row in rows]


def save_duplicate_analysis(
    invoice_id: int,
    duplicate_status: str,
    duplicate_candidates: list[dict],
    warnings: list[dict],
    review_status: str,
):
    with connect() as conn:
        conn.execute(
            """
            UPDATE invoices
            SET duplicate_status = ?, duplicate_candidates_json = ?,
                warnings_json = ?, review_status = ?
            WHERE id = ?
            """,
            (
                duplicate_status,
                json.dumps(duplicate_candidates),
                json.dumps(warnings),
                review_status,
                invoice_id,
            ),
        )


def save_duplicate_metadata(
    conn: sqlite3.Connection,
    invoice_id: int,
    duplicate_status: str,
    duplicate_candidates: list[dict],
) -> bool:
    cursor = conn.execute(
        """
        UPDATE invoices
        SET duplicate_status = ?, duplicate_candidates_json = ?
        WHERE id = ? AND extraction_method = 'gemini'
        """,
        (
            duplicate_status,
            json.dumps(duplicate_candidates),
            invoice_id,
        ),
    )
    return cursor.rowcount == 1


def update_invoice(invoice_id: int, extracted: dict, review_notes: str, mark_reviewed: bool):
    invoice = get_invoice(invoice_id)
    if not invoice:
        return False

    with connect() as conn:
        conn.execute(
            """
            UPDATE invoices
            SET extracted_json = ?, review_notes = ?, reviewed = ?
            WHERE id = ?
            """,
            (
                json.dumps(extracted),
                review_notes,
                1 if mark_reviewed else 0,
                invoice_id,
            ),
        )
    from .duplicates import reconcile_duplicate_records
    reconcile_duplicate_records()
    return True
