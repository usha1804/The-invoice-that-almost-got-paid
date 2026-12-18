import asyncio
import json
import logging
from types import SimpleNamespace

import fitz
import pytest

import app.extraction as extraction
import app.gemini_extraction as gemini_extraction
from app.gemini_extraction import GeminiExtractionFailure


def make_pdf(path, text="Synthetic invoice fixture"):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    document.save(path)
    document.close()


def valid_gemini_response():
    return {
        "vendor": "Acme Supplies",
        "invoice_number": "INV-100",
        "invoice_date": "2026-01-10",
        "due_date": "2026-02-10",
        "line_items": [
            {
                "description": "Desk",
                "quantity": 2,
                "unit_price": 50,
                "line_total": 100,
                "uncertain": False,
            }
        ],
        "subtotal": 100,
        "tax": 20,
        "total_amount": 120,
    }


class FakeInteractions:
    def __init__(self, results):
        self.results = list(results)
        self.arguments = []

    async def create(self, **kwargs):
        self.arguments.append(kwargs)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(output_text=result)


class FakeAsyncClient:
    def __init__(self, interactions):
        self.interactions = interactions

    async def aclose(self):
        pass


class FakeGoogleClient:
    def __init__(self, results):
        self.interactions = FakeInteractions(results)
        self.aio = FakeAsyncClient(self.interactions)

    def close(self):
        pass


def install_fake_client(monkeypatch, *results):
    fake_client = FakeGoogleClient(results)
    received_config = {}

    def fake_create_client(api_key, timeout_seconds):
        received_config["api_key"] = api_key
        received_config["timeout_seconds"] = timeout_seconds
        return fake_client

    monkeypatch.setattr(gemini_extraction, "create_client", fake_create_client)
    return fake_client, received_config


def test_missing_api_key_fails_without_calling_any_other_extractor(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    path = tmp_path / "invoice.pdf"
    make_pdf(path)

    with pytest.raises(GeminiExtractionFailure) as failure:
        asyncio.run(extraction.extract_invoice(str(path), "application/pdf"))

    assert failure.value.category == "not_configured"
    assert not hasattr(extraction, "regex_fallback")
    assert not hasattr(extraction, "extract_text")


def test_successful_mocked_gemini_uses_structured_pdf_input_and_configurable_timeout(
    tmp_path, monkeypatch, caplog
):
    caplog.set_level(logging.INFO)
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-model")
    monkeypatch.setenv("GEMINI_REQUEST_TIMEOUT_SECONDS", "90")
    path = tmp_path / "invoice.pdf"
    make_pdf(path)
    fake_client, config = install_fake_client(
        monkeypatch, json.dumps(valid_gemini_response())
    )

    extracted = asyncio.run(extraction.extract_invoice(str(path), "application/pdf"))

    request = fake_client.interactions.arguments[0]
    assert extracted.invoice_number == "INV-100"
    assert extracted.total_amount == 120
    assert request["model"] == "gemini-test-model"
    assert request["store"] is False
    assert request["response_format"]["mime_type"] == "application/json"
    assert request["input"][1]["type"] == "document"
    assert request["input"][1]["mime_type"] == "application/pdf"
    assert config == {"api_key": "test-secret", "timeout_seconds": 90}
    assert "api_key_configured=true" in caplog.text
    assert "fallback_activated=false" in caplog.text
    assert "test-secret" not in caplog.text


def test_gemini_accepts_inline_image_input(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    path = tmp_path / "invoice.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    fake_client, _ = install_fake_client(
        monkeypatch, json.dumps(valid_gemini_response())
    )

    extracted = asyncio.run(extraction.extract_invoice(str(path), "image/png"))

    assert extracted.invoice_number == "INV-100"
    assert fake_client.interactions.arguments[0]["input"][1]["type"] == "image"
    assert fake_client.interactions.arguments[0]["input"][1]["mime_type"] == "image/png"


def test_timeout_is_retried_once_and_then_fails_without_fallback(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    monkeypatch.setattr(gemini_extraction, "RETRY_BACKOFF_SECONDS", 0)
    path = tmp_path / "invoice.pdf"
    make_pdf(path)
    fake_client, _ = install_fake_client(
        monkeypatch,
        asyncio.TimeoutError(),
        asyncio.TimeoutError(),
    )

    with pytest.raises(GeminiExtractionFailure) as failure:
        asyncio.run(extraction.extract_invoice(str(path), "application/pdf"))

    assert failure.value.category == "timeout"
    assert failure.value.retryable is True
    assert failure.value.timeout_source == "application_deadline"
    assert len(fake_client.interactions.arguments) == 2
    assert not hasattr(extraction, "regex_fallback")


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (type("Unauthorized", (Exception,), {"status_code": 401})(), "invalid_credentials"),
        (
            type("BadRequest", (Exception,), {"status_code": 400})(
                "API key not valid"
            ),
            "invalid_credentials",
        ),
        (type("UnsupportedModel", (Exception,), {"status_code": 404})(), "unsupported_model"),
        (
            type("RateLimitError", (Exception,), {"status_code": 429})(
                "Daily request limit exceeded"
            ),
            "quota",
        ),
    ],
)
def test_permanent_provider_errors_are_not_retried(
    tmp_path, monkeypatch, error, category
):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    path = tmp_path / "invoice.pdf"
    make_pdf(path)
    fake_client, _ = install_fake_client(monkeypatch, error)

    with pytest.raises(GeminiExtractionFailure) as failure:
        asyncio.run(extraction.extract_invoice(str(path), "application/pdf"))

    assert failure.value.category == category
    assert failure.value.retryable is False
    assert len(fake_client.interactions.arguments) == 1


def test_transient_provider_error_retries_once_then_succeeds(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    monkeypatch.setattr(gemini_extraction, "RETRY_BACKOFF_SECONDS", 0)
    path = tmp_path / "invoice.pdf"
    make_pdf(path)
    transient = type("Unavailable", (Exception,), {"status_code": 503})()
    fake_client, _ = install_fake_client(
        monkeypatch,
        transient,
        json.dumps(valid_gemini_response()),
    )

    extracted = asyncio.run(extraction.extract_invoice(str(path), "application/pdf"))

    assert extracted.invoice_number == "INV-100"
    assert len(fake_client.interactions.arguments) == 2


def test_malformed_gemini_response_fails_without_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    path = tmp_path / "invoice.pdf"
    make_pdf(path)
    fake_client, _ = install_fake_client(monkeypatch, "not JSON")

    with pytest.raises(GeminiExtractionFailure) as failure:
        asyncio.run(extraction.extract_invoice(str(path), "application/pdf"))

    assert failure.value.category == "malformed_response"
    assert failure.value.retryable is False
    assert len(fake_client.interactions.arguments) == 1


def test_unknown_sdk_exception_keeps_sanitized_diagnostic_context(
    tmp_path, monkeypatch, caplog
):
    caplog.set_level(logging.WARNING)
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-model")
    path = tmp_path / "invoice.pdf"
    make_pdf(path)
    error = type(
        "UnexpectedSDKError",
        (Exception,),
        {"status_code": 400, "status": "INVALID_ARGUMENT"},
    )("Request rejected; Authorization: Bearer test-secret")
    install_fake_client(monkeypatch, error)

    with pytest.raises(GeminiExtractionFailure) as failure:
        asyncio.run(extraction.extract_invoice(str(path), "application/pdf"))

    assert failure.value.category == "provider_error"
    assert failure.value.exception_class == "UnexpectedSDKError"
    assert failure.value.provider_code == "INVALID_ARGUMENT"
    assert failure.value.http_status == 400
    assert failure.value.request_stage == "sdk_request"
    assert failure.value.model == "gemini-test-model"
    assert failure.value.attempt == 1
    assert "Request rejected" in failure.value.diagnostic_message
    assert "test-secret" not in caplog.text
    assert "Authorization: Bearer" not in caplog.text
    assert "exception_class=UnexpectedSDKError" in caplog.text
    assert "provider_code=INVALID_ARGUMENT" in caplog.text
    assert "request_stage=sdk_request" in caplog.text
    assert "model=gemini-test-model" in caplog.text
    assert "attempt=1" in caplog.text


def test_unsupported_document_provider_error_has_specific_category():
    error = type("BadRequest", (Exception,), {"status_code": 400})(
        "Unsupported document MIME type"
    )

    category, status, retryable, _ = gemini_extraction._failure_details(error)

    assert category == "unsupported_document"
    assert status == 400
    assert retryable is False


def test_provider_code_is_recovered_from_sdk_error_payload():
    error = type("InternalServerError", (Exception,), {"status_code": 503})(
        "Error code: 503 - {'error': {'message': 'Busy', 'code': 'service_unavailable'}}"
    )

    assert gemini_extraction._provider_error_code(error) == "service_unavailable"


def test_network_errors_remain_retryable():
    error = type("NetworkError", (Exception,), {})("connection unavailable")

    category, status, retryable, _ = gemini_extraction._failure_details(error)

    assert category == "network_error"
    assert status is None
    assert retryable is True


def test_request_timeout_configuration_is_bounded(monkeypatch):
    monkeypatch.setenv("GEMINI_REQUEST_TIMEOUT_SECONDS", "301")

    with pytest.raises(GeminiExtractionFailure) as failure:
        gemini_extraction.request_timeout_seconds()

    assert failure.value.category == "invalid_timeout_configuration"


def test_sdk_internal_retries_are_disabled_in_favor_of_bounded_application_retry():
    client = gemini_extraction.create_client("placeholder", 45)

    try:
        retry_config = client.aio.interactions.sdk_configuration.retry_config
        assert retry_config.max_retries == 0
        assert client.aio.interactions.sdk_configuration.timeout_ms == 45000
    finally:
        client.close()


def test_sdk_timeout_is_classified_separately_from_application_deadline():
    category, _, retryable, timeout_source = gemini_extraction._failure_details(
        type("ReadTimeout", (Exception,), {})()
    )

    assert category == "timeout"
    assert retryable is True
    assert timeout_source == "sdk_request"
