import json
import io
import fitz
import pytest
from fastapi.testclient import TestClient
from app.main import app, extraction_failure_response
from app.gemini_extraction import GeminiExtractionFailure
from app.models import ExtractedInvoice


def make_pdf(text: str) -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    output = io.BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def valid_extracted_invoice(**overrides):
    values = {
        "vendor": "Test Council Supplier",
        "invoice_number": "INV-API-1",
        "invoice_date": "2026-03-01",
        "due_date": "2026-03-31",
        "line_items": [
            {
                "description": "Service",
                "quantity": 1,
                "unit_price": 25,
                "line_total": 25,
            }
        ],
        "subtotal": 25,
        "tax": 5,
        "total_amount": 30,
    }
    values.update(overrides)
    return ExtractedInvoice(**values)


@pytest.fixture
def client(monkeypatch, tmp_path):
    import app.database as database
    import app.main as main
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path / "uploads")
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_upload_validation(client):
    health = client.get("/api/health")
    assert health.status_code == 200

    preflight = client.options(
        "/api/invoices/upload",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"

    empty = client.post(
        "/api/invoices/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty.status_code == 400

    unsupported = client.post(
        "/api/invoices/upload",
        files={"file": ("invoice.txt", b"hello", "text/plain")},
    )
    assert unsupported.status_code == 415


def test_upload_rejects_mismatched_content_and_oversized_files(client, monkeypatch):
    mismatched = client.post(
        "/api/invoices/upload",
        files={"file": ("invoice.pdf", b"not a pdf", "application/pdf")},
    )
    assert mismatched.status_code == 415
    assert "contents do not match" in mismatched.json()["detail"]

    mismatched_type = client.post(
        "/api/invoices/upload",
        files={"file": ("invoice.pdf", b"%PDF-1.7\n", "image/jpeg")},
    )
    assert mismatched_type.status_code == 415
    assert "declared content type" in mismatched_type.json()["detail"]

    import app.main as main
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 8)
    oversized = client.post(
        "/api/invoices/upload",
        files={"file": ("invoice.pdf", b"%PDF-1.7 data", "application/pdf")},
    )
    assert oversized.status_code == 413


def test_missing_key_preserves_document_and_does_not_return_success(
    client, tmp_path
):
    failed = client.post(
        "/api/invoices/upload",
        files={"file": ("corrupt.pdf", b"%PDF-1.7\nnot a valid document", "application/pdf")},
    )
    assert failed.status_code == 503
    body = failed.json()
    assert body["extraction_method"] == "failed"
    assert body["review_status"] == "AI EXTRACTION FAILED"
    assert body["error_category"] == "not_configured"
    assert body["invoice_id"]
    assert "extracted" not in body

    import app.database as database

    stored = database.get_invoice(body["invoice_id"])
    assert stored["extraction_method"] == "failed"
    assert stored["review_status"] == "AI EXTRACTION FAILED"
    assert stored["extracted_json"] == "{}"
    assert (tmp_path / "uploads" / stored["stored_filename"]).read_bytes() == (
        b"%PDF-1.7\nnot a valid document"
    )
    document = client.get(f"/api/invoices/{body['invoice_id']}/document")
    assert document.status_code == 200
    assert document.content == b"%PDF-1.7\nnot a valid document"


@pytest.mark.parametrize(
    ("category", "status_code", "message_fragment"),
    [
        ("invalid_credentials", 503, "credentials"),
        ("unsupported_model", 503, "model is unavailable"),
        ("quota", 503, "quota"),
        ("transient_provider_error", 503, "high demand"),
        ("network_error", 503, "could not connect"),
        ("timeout", 504, "timed out"),
        ("unsupported_document", 415, "could not process this document"),
        ("malformed_response", 502, "invalid invoice response"),
    ],
)
def test_extraction_failure_response_is_specific_and_safe(
    category, status_code, message_fragment
):
    response = extraction_failure_response(27, GeminiExtractionFailure(category))
    body = json.loads(response.body)

    assert response.status_code == status_code
    assert message_fragment in body["detail"]
    assert body["error_category"] == category
    assert "traceback" not in body["detail"].lower()


def test_pdf_upload_and_history(client, monkeypatch):
    import app.main as main

    async def fake_extract_invoice(_path, _mime_type):
        return valid_extracted_invoice()

    monkeypatch.setattr(main, "extract_invoice", fake_extract_invoice)
    pdf = make_pdf(
        "Vendor: Test Council Supplier\n"
        "Invoice Number: INV-API-1\n"
        "Invoice Date: 2026-03-01\n"
        "Due Date: 2026-03-31\n"
        "Service 1 x 25.00 = 25.00\n"
        "Subtotal: 25.00\n"
        "Tax: 5.00\n"
        "Total: 30.00\n"
    )
    response = client.post(
        "/api/invoices/upload",
        files={"file": (r"..\private\api-invoice.pdf", pdf, "application/pdf")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["original_filename"] == "api-invoice.pdf"
    assert body["extracted"]["invoice_number"] == "INV-API-1"
    assert body["extracted"]["total_amount"] == 30.0
    assert body["review_status"] in (
        "READY FOR HUMAN REVIEW",
        "NEEDS HUMAN REVIEW",
        "POSSIBLE DUPLICATE",
    )
    assert body["extraction_method"] == "gemini"
    assert body["original_extracted"] == body["extracted"]


def test_incomplete_and_inconsistent_extraction_requires_human_review(
    client, monkeypatch
):
    import app.main as main
    results = iter(
        [
            ExtractedInvoice(vendor="Supplier", invoice_number=None),
            ExtractedInvoice(
                vendor="Supplier",
                invoice_number="INV-ARITHMETIC",
                invoice_date="2026-03-01",
                due_date="2026-03-31",
                line_items=[
                    {
                        "description": "Service",
                        "quantity": 2,
                        "unit_price": 50,
                        "line_total": 90,
                    }
                ],
                subtotal=90,
                tax=10,
                total_amount=99,
            ),
        ]
    )

    async def fake_extract_invoice(_path, _mime_type):
        return next(results)

    monkeypatch.setattr(main, "extract_invoice", fake_extract_invoice)
    for filename in ("missing.pdf", "arithmetic.pdf"):
        response = client.post(
            "/api/invoices/upload",
            files={"file": (filename, make_pdf("invoice text"), "application/pdf")},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["review_status"] == "NEEDS HUMAN REVIEW"
        assert body["extraction_method"] == "gemini"
        assert body["original_extracted"] == body["extracted"]
        if filename == "missing.pdf":
            assert any(
                warning["code"] == "MISSING_REQUIRED_FIELD"
                for warning in body["warnings"]
            )
        else:
            assert any(
                warning["code"] == "LINE_ITEM_ARITHMETIC"
                for warning in body["warnings"]
            )
            assert any(
                warning["code"] == "TOTAL_MISMATCH"
                for warning in body["warnings"]
            )


def test_original_extracted_values_survive_human_corrections(client, monkeypatch):
    import app.main as main

    async def fake_extract_invoice(_path, _mime_type):
        return valid_extracted_invoice()

    monkeypatch.setattr(main, "extract_invoice", fake_extract_invoice)
    pdf = make_pdf(
        "Vendor: Test Council Supplier\n"
        "Invoice Number: INV-ORIGINAL\n"
        "Invoice Date: 2026-03-01\n"
        "Due Date: 2026-03-31\n"
        "Service 1 x 25.00 = 25.00\n"
        "Subtotal: 25.00\n"
        "Tax: 5.00\n"
        "Total: 30.00\n"
    )
    uploaded = client.post(
        "/api/invoices/upload",
        files={"file": ("original.pdf", pdf, "application/pdf")},
    ).json()
    edited = dict(uploaded["extracted"])
    edited["vendor"] = "Corrected supplier"

    response = client.put(
        f"/api/invoices/{uploaded['invoice_id']}",
        json={
            "extracted": edited,
            "review_notes": "Verified source",
            "mark_reviewed": True,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extracted"]["vendor"] == "Corrected supplier"
    assert body["original_extracted"]["vendor"] == "Test Council Supplier"


def test_failed_extraction_can_be_retried_without_reuploading_document(
    client, monkeypatch, tmp_path
):
    import app.database as database
    import app.main as main

    attempts = 0

    async def fake_extract_invoice(_path, _mime_type):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise GeminiExtractionFailure("timeout", retryable=True)
        return valid_extracted_invoice(invoice_number="INV-RETRIED")

    monkeypatch.setattr(main, "extract_invoice", fake_extract_invoice)
    pdf = make_pdf("Original document for retry")
    response = client.post(
        "/api/invoices/upload",
        files={"file": ("retry.pdf", pdf, "application/pdf")},
    )

    assert response.status_code == 504
    failed_body = response.json()
    assert failed_body["extraction_method"] == "failed"
    assert failed_body["error_category"] == "timeout"
    invoice_id = failed_body["invoice_id"]
    stored = database.get_invoice(invoice_id)
    assert stored["extraction_error_category"] == "timeout"
    original_document = client.get(f"/api/invoices/{invoice_id}/document")
    assert original_document.status_code == 200
    assert original_document.content == pdf

    retried = client.post(f"/api/invoices/{invoice_id}/retry-extraction")

    assert retried.status_code == 200
    assert retried.json()["extraction_method"] == "gemini"
    assert retried.json()["extracted"]["invoice_number"] == "INV-RETRIED"
    assert attempts == 2
    assert client.get(f"/api/invoices/{invoice_id}/document").content == pdf


def test_successful_ai_extraction_keeps_validation_and_duplicate_checks(
    client, monkeypatch
):
    import app.main as main

    async def fake_extract_invoice(_path, _mime_type):
        return valid_extracted_invoice()

    monkeypatch.setattr(main, "extract_invoice", fake_extract_invoice)
    pdf = make_pdf("Synthetic invoice")

    first = client.post(
        "/api/invoices/upload",
        files={"file": ("first.pdf", pdf, "application/pdf")},
    )
    duplicate = client.post(
        "/api/invoices/upload",
        files={"file": ("duplicate.pdf", pdf, "application/pdf")},
    )

    assert first.status_code == 200
    assert first.json()["review_status"] == "READY FOR HUMAN REVIEW"
    assert duplicate.status_code == 200
    assert duplicate.json()["extraction_method"] == "gemini"
    assert duplicate.json()["review_status"] == "POSSIBLE DUPLICATE"
    assert duplicate.json()["duplicate_candidates"][0]["invoice_id"] == first.json()["invoice_id"]
