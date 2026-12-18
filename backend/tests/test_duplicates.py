import copy
import json
import sqlite3

import pytest

import app.database as database
from app.duplicates import (
    detect_duplicates,
    reconcile_duplicate_records,
    refresh_duplicate_metadata,
)
from app.validation import validate_invoice


@pytest.fixture
def isolated_database(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.db")
    database.init_db()
    return database


def valid_invoice():
    return {
        "vendor": "Acme Supplies",
        "invoice_number": "INV-100",
        "invoice_date": "2026-01-10",
        "due_date": "2026-02-10",
        "line_items": [
            {"description": "Desk", "quantity": 2, "unit_price": 50.0, "line_total": 100.0}
        ],
        "subtotal": 100.0,
        "tax": 20.0,
        "total_amount": 120.0,
        "evidence": {},
        "uncertain_fields": [],
    }


def store_invoice(database_module, name, extracted, created_at=None):
    invoice_id = database_module.create_invoice(
        name,
        f"stored-{name}",
        f"hash-{name}",
        "gemini",
        extracted,
        validate_invoice(extracted),
        "no_duplicate",
        [],
        "READY FOR HUMAN REVIEW",
    )
    if created_at:
        with database_module.connect() as conn:
            conn.execute(
                "UPDATE invoices SET created_at = ? WHERE id = ?",
                (created_at, invoice_id),
            )
    return invoice_id


def test_original_invoice_remains_ready(isolated_database):
    invoice_id = store_invoice(isolated_database, "original.pdf", valid_invoice())

    reconcile_duplicate_records()

    invoice = isolated_database.get_invoice(invoice_id)
    assert invoice["duplicate_status"] == "no_duplicate"
    assert invoice["duplicate_candidates_json"] == "[]"
    assert invoice["review_status"] == "READY FOR HUMAN REVIEW"


def test_later_duplicate_references_earliest_invoice(isolated_database):
    extracted = valid_invoice()
    original_id = store_invoice(isolated_database, "original.pdf", extracted)
    duplicate_id = store_invoice(isolated_database, "duplicate.pdf", extracted)

    reconcile_duplicate_records()

    original = isolated_database.get_invoice(original_id)
    duplicate = isolated_database.get_invoice(duplicate_id)
    candidates = json.loads(duplicate["duplicate_candidates_json"])
    assert original["review_status"] == "READY FOR HUMAN REVIEW"
    assert duplicate["duplicate_status"] == "exact_duplicate"
    assert duplicate["review_status"] == "POSSIBLE DUPLICATE"
    assert [candidate["invoice_id"] for candidate in candidates] == [original_id]
    assert candidates[0]["original_filename"] == "original.pdf"
    assert candidates[0]["match_count"] == 4
    assert "same invoice date" in candidates[0]["reasons"]


def test_equivalent_iso_date_representations_match(isolated_database):
    original = valid_invoice()
    original["invoice_date"] = "2026-01-10"
    original_id = store_invoice(isolated_database, "original.pdf", original)
    duplicate = copy.deepcopy(original)
    duplicate["invoice_date"] = "20260110"
    duplicate_id = store_invoice(isolated_database, "duplicate.pdf", duplicate)

    reconcile_duplicate_records()

    stored = isolated_database.get_invoice(duplicate_id)
    candidate = json.loads(stored["duplicate_candidates_json"])[0]
    assert candidate["invoice_id"] == original_id
    assert candidate["match_count"] == 4
    assert "same invoice date" in candidate["reasons"]
    assert stored["duplicate_status"] == "exact_duplicate"


def test_identical_invalid_nonempty_dates_do_not_match(isolated_database):
    original = valid_invoice()
    original["invoice_date"] = "12/03/2026"
    original_id = store_invoice(isolated_database, "original.pdf", original)
    duplicate = copy.deepcopy(original)
    duplicate["total_amount"] = 121.0
    duplicate_id = store_invoice(isolated_database, "duplicate.pdf", duplicate)

    reconcile_duplicate_records()

    stored = isolated_database.get_invoice(duplicate_id)
    assert stored["duplicate_status"] == "no_duplicate"
    assert json.loads(stored["duplicate_candidates_json"]) == []
    assert isolated_database.get_invoice(original_id)["duplicate_status"] == "no_duplicate"


def test_missing_dates_on_both_invoices_do_not_match(isolated_database):
    original = valid_invoice()
    original["invoice_date"] = None
    original_id = store_invoice(isolated_database, "original.pdf", original)
    duplicate = copy.deepcopy(original)
    duplicate["invoice_date"] = ""
    duplicate_id = store_invoice(isolated_database, "duplicate.pdf", duplicate)

    reconcile_duplicate_records()

    stored = isolated_database.get_invoice(duplicate_id)
    candidate = json.loads(stored["duplicate_candidates_json"])[0]
    assert candidate["invoice_id"] == original_id
    assert candidate["match_count"] == 3
    assert candidate["reasons"] == ["same vendor", "same invoice number", "same total"]
    assert stored["duplicate_status"] == "possible_duplicate"


def test_messy_invoice_pair_with_invalid_dates_is_only_a_possible_duplicate(
    isolated_database,
):
    invoice = valid_invoice()
    invoice.update(
        vendor="NORTHSTAR",
        invoice_number="NS-7789",
        invoice_date="12/03/2026",
        due_date="03/25/2026",
        line_items=[
            {
                "description": "Repair visit",
                "quantity": 1,
                "unit_price": 125,
                "line_total": 125,
            }
        ],
        subtotal=None,
        tax=25,
        total_amount=150,
    )
    original_id = store_invoice(isolated_database, "invoice-19.pdf", invoice)
    duplicate_id = store_invoice(
        isolated_database, "invoice-32.pdf", copy.deepcopy(invoice)
    )

    reconcile_duplicate_records()

    stored = isolated_database.get_invoice(duplicate_id)
    candidate = json.loads(stored["duplicate_candidates_json"])[0]
    assert candidate["invoice_id"] == original_id
    assert candidate["match_count"] == 3
    assert candidate["reasons"] == ["same vendor", "same invoice number", "same total"]
    assert stored["duplicate_status"] == "possible_duplicate"
    assert stored["review_status"] == "NEEDS HUMAN REVIEW"


def test_refresh_duplicate_metadata_only_updates_duplicate_fields_and_is_repeatable(
    isolated_database,
):
    duplicate_invoice = valid_invoice()
    duplicate_invoice.update(
        vendor="NORTHSTAR",
        invoice_number="NS-7789",
        invoice_date="12/03/2026",
        due_date="03/25/2026",
        line_items=[
            {
                "description": "Repair visit",
                "quantity": 1,
                "unit_price": 125,
                "line_total": 125,
            }
        ],
        subtotal=None,
        tax=25,
        total_amount=150,
    )

    for invoice_id in range(1, 33):
        if invoice_id in (19, 32):
            extracted = copy.deepcopy(duplicate_invoice)
        else:
            extracted = valid_invoice()
            extracted.update(
                vendor=f"Supplier {invoice_id}",
                invoice_number=f"INV-{invoice_id}",
            )
        stored_id = store_invoice(
            isolated_database,
            f"invoice-{invoice_id}.pdf",
            extracted,
        )
        assert stored_id == invoice_id

    with isolated_database.connect() as conn:
        conn.execute(
            """
            UPDATE invoices
            SET duplicate_status = 'exact_duplicate',
                duplicate_candidates_json = ?
            WHERE id = 32
            """,
            (
                json.dumps(
                    [
                        {
                            "invoice_id": 19,
                            "original_filename": "invoice-19.pdf",
                            "match_count": 4,
                            "reasons": [
                                "same vendor",
                                "same invoice number",
                                "same invoice date",
                                "same total",
                            ],
                        }
                    ]
                ),
            ),
        )
        conn.execute(
            """
            UPDATE invoices
            SET review_status = 'NEEDS HUMAN REVIEW',
                review_notes = 'Preserve this reviewer note.',
                reviewed = 1
            WHERE id = 19
            """
        )
        conn.execute(
            """
            UPDATE invoices
            SET review_status = 'NEEDS HUMAN REVIEW',
                review_notes = 'Do not overwrite this note.',
                reviewed = 0
            WHERE id = 32
            """
        )

    duplicate_columns = {"duplicate_status", "duplicate_candidates_json"}

    def snapshot(exclude_duplicate_columns=False):
        with isolated_database.connect() as conn:
            rows = conn.execute("SELECT * FROM invoices ORDER BY id").fetchall()
        return {
            row["id"]: {
                key: row[key]
                for key in row.keys()
                if not exclude_duplicate_columns or key not in duplicate_columns
            }
            for row in rows
        }

    before = snapshot(exclude_duplicate_columns=True)
    assert refresh_duplicate_metadata() == 32

    after_first_refresh = snapshot()
    refreshed = isolated_database.get_invoice(32)
    candidates = json.loads(refreshed["duplicate_candidates_json"])
    assert refreshed["duplicate_status"] == "possible_duplicate"
    assert len(candidates) == 1
    assert candidates[0]["invoice_id"] == 19
    assert candidates[0]["match_count"] == 3
    assert candidates[0]["reasons"] == [
        "same vendor",
        "same invoice number",
        "same total",
    ]
    assert snapshot(exclude_duplicate_columns=True) == before
    assert isolated_database.get_invoice(19)["reviewed"] == 1
    assert refreshed["reviewed"] == 0

    assert refresh_duplicate_metadata() == 32
    assert snapshot() == after_first_refresh


def test_current_invoice_is_never_its_own_candidate(isolated_database):
    invoice_id = store_invoice(isolated_database, "original.pdf", valid_invoice())

    status, candidates = detect_duplicates(invoice_id, valid_invoice())

    assert status == "no_duplicate"
    assert candidates == []


def test_repeated_uploads_reference_one_earliest_invoice(isolated_database):
    extracted = valid_invoice()
    first_id = store_invoice(isolated_database, "first.pdf", extracted)
    second_id = store_invoice(isolated_database, "second.pdf", extracted)
    third_id = store_invoice(isolated_database, "third.pdf", extracted)

    reconcile_duplicate_records()

    for invoice_id in (second_id, third_id):
        stored = isolated_database.get_invoice(invoice_id)
        candidates = json.loads(stored["duplicate_candidates_json"])
        assert stored["review_status"] == "POSSIBLE DUPLICATE"
        assert [candidate["invoice_id"] for candidate in candidates] == [first_id]
    assert isolated_database.get_invoice(first_id)["review_status"] == "READY FOR HUMAN REVIEW"


def test_timestamp_then_id_defines_chronology(isolated_database):
    extracted = valid_invoice()
    first_inserted_id = store_invoice(
        isolated_database, "later-time.pdf", extracted, "2026-01-02 00:00:00"
    )
    second_inserted_id = store_invoice(
        isolated_database, "earlier-time.pdf", extracted, "2026-01-01 00:00:00"
    )

    reconcile_duplicate_records()

    earlier = isolated_database.get_invoice(second_inserted_id)
    later = isolated_database.get_invoice(first_inserted_id)
    assert earlier["review_status"] == "READY FOR HUMAN REVIEW"
    assert later["review_status"] == "POSSIBLE DUPLICATE"
    assert json.loads(later["duplicate_candidates_json"])[0]["invoice_id"] == second_inserted_id


@pytest.mark.parametrize(
    ("change", "expected_warning"),
    [
        (lambda invoice: invoice.update(due_date=None), "MISSING_REQUIRED_FIELD"),
        (lambda invoice: invoice.update(total_amount=119.0), "TOTAL_MISMATCH"),
        (lambda invoice: invoice.update(invoice_date="not-a-date"), "INVALID_INVOICE_DATE"),
    ],
)
def test_validation_errors_override_duplicate_status(
    isolated_database, change, expected_warning
):
    original = valid_invoice()
    original_id = store_invoice(isolated_database, "original.pdf", original)
    changed = copy.deepcopy(original)
    change(changed)
    invalid_id = store_invoice(isolated_database, "invalid-duplicate.pdf", changed)

    reconcile_duplicate_records()

    invalid = isolated_database.get_invoice(invalid_id)
    warnings = json.loads(invalid["warnings_json"])
    candidates = json.loads(invalid["duplicate_candidates_json"])
    assert any(warning["code"] == expected_warning for warning in warnings)
    assert candidates[0]["invoice_id"] == original_id
    assert invalid["review_status"] == "NEEDS HUMAN REVIEW"


def test_existing_statuses_are_reconciled_without_deleting_records(isolated_database):
    extracted = valid_invoice()
    original_id = store_invoice(isolated_database, "original.pdf", extracted)
    duplicate_id = store_invoice(isolated_database, "duplicate.pdf", extracted)
    with isolated_database.connect() as conn:
        conn.execute(
            """
            UPDATE invoices SET duplicate_status = 'exact_duplicate',
                duplicate_candidates_json = '[{"invoice_id":999}]',
                review_status = 'POSSIBLE DUPLICATE'
            """
        )

    isolated_database.init_db()

    original = isolated_database.get_invoice(original_id)
    duplicate = isolated_database.get_invoice(duplicate_id)
    assert original["review_status"] == "READY FOR HUMAN REVIEW"
    assert original["duplicate_status"] == "no_duplicate"
    assert duplicate["review_status"] == "POSSIBLE DUPLICATE"
    assert original["extraction_method"] == "gemini"
    assert duplicate["extraction_method"] == "gemini"
    assert json.loads(duplicate["duplicate_candidates_json"])[0]["invoice_id"] == original_id
    with isolated_database.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 2
        assert conn.execute(
            "SELECT COUNT(*) FROM invoices WHERE stored_filename LIKE 'stored-%'"
        ).fetchone()[0] == 2


def test_legacy_database_migration_preserves_history_and_marks_unknown_method(
    monkeypatch, tmp_path
):
    database_path = tmp_path / "legacy.db"
    extracted = json.dumps(valid_invoice())
    with sqlite3.connect(database_path) as conn:
        conn.execute(
            """
            CREATE TABLE invoices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                file_hash TEXT NOT NULL,
                extracted_json TEXT NOT NULL,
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
        conn.execute(
            """
            INSERT INTO invoices (
                original_filename, stored_filename, file_hash, extracted_json,
                warnings_json, duplicate_status, duplicate_candidates_json,
                review_status
            ) VALUES (?, ?, ?, ?, '[]', 'no_duplicate', '[]', 'NEEDS HUMAN REVIEW')
            """,
            ("legacy.pdf", "stored-legacy.pdf", "legacy-hash", extracted),
        )

    monkeypatch.setattr(database, "DB_PATH", database_path)
    database.init_db()

    migrated = database.get_invoice(1)
    assert migrated["original_filename"] == "legacy.pdf"
    assert migrated["stored_filename"] == "stored-legacy.pdf"
    assert migrated["extraction_method"] == "unknown"
    assert json.loads(migrated["original_extracted_json"]) == valid_invoice()
    with database.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 1
