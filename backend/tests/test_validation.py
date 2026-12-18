from app.validation import validate_invoice


def test_clean_invoice_has_no_warnings():
    extracted = {
        "vendor": "Acme Supplies",
        "invoice_number": "INV-100",
        "invoice_date": "2026-01-10",
        "due_date": "2026-02-10",
        "subtotal": 100.0,
        "tax": 20.0,
        "total_amount": 120.0,
        "line_items": [
            {"description": "Desk", "quantity": 2, "unit_price": 50.0, "line_total": 100.0}
        ],
    }
    assert validate_invoice(extracted) == []


def test_arithmetic_and_required_fields_are_checked():
    extracted = {
        "vendor": None,
        "invoice_number": "INV-101",
        "invoice_date": "2026-02-10",
        "due_date": "2026-02-01",
        "subtotal": 90.0,
        "tax": 10.0,
        "total_amount": 99.0,
        "line_items": [
            {"description": "Service", "quantity": 2, "unit_price": 50.0, "line_total": 101.0}
        ],
    }
    codes = {warning["code"] for warning in validate_invoice(extracted)}
    assert "MISSING_REQUIRED_FIELD" in codes
    assert "DUE_BEFORE_INVOICE" in codes
    assert "LINE_ITEM_ARITHMETIC" in codes
    assert "SUBTOTAL_MISMATCH" in codes
    assert "TOTAL_MISMATCH" in codes


def test_uncertain_or_blank_line_item_fields_require_review():
    extracted = {
        "vendor": "Acme Supplies",
        "invoice_number": "INV-102",
        "invoice_date": "2026-01-10",
        "due_date": "2026-02-10",
        "subtotal": 0.0,
        "tax": 0.0,
        "total_amount": 0.0,
        "line_items": [
            {
                "description": " ",
                "quantity": 0,
                "unit_price": 0,
                "line_total": 0,
                "uncertain": True,
            }
        ],
    }

    codes = {warning["code"] for warning in validate_invoice(extracted)}

    assert "INCOMPLETE_LINE_ITEM" in codes
    assert "UNCERTAIN_LINE_ITEM" in codes
