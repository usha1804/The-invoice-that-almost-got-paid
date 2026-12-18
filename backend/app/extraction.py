import logging
import os

from .gemini_extraction import (
    DEFAULT_GEMINI_MODEL,
    GeminiExtractionFailure,
    extract_with_gemini,
)
from .models import ExtractedInvoice


logger = logging.getLogger(__name__)


async def extract_invoice(path: str, mime_type: str) -> ExtractedInvoice:
    api_key_configured = bool(os.getenv("GEMINI_API_KEY", "").strip())
    model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    safe_model = "".join(character for character in model if character.isprintable())[:100]

    logger.info(
        "Invoice extraction configuration: api_key_configured=%s model=%s "
        "provider_attempted=gemini",
        str(api_key_configured).lower(),
        safe_model,
    )
    try:
        extracted = await extract_with_gemini(path, mime_type)
    except GeminiExtractionFailure as exc:
        logger.error(
            "Invoice extraction failed: provider_attempted=gemini "
            "fallback_activated=false error_category=%s exception_class=%s "
            "exception_message=%s provider_code=%s http_status=%s "
            "request_stage=%s model=%s attempt=%s timeout_source=%s",
            exc.category,
            exc.exception_class or "none",
            exc.diagnostic_message or "none",
            exc.provider_code or "none",
            exc.http_status if exc.http_status is not None else "none",
            exc.request_stage or "none",
            safe_model,
            exc.attempt if exc.attempt is not None else "none",
            exc.timeout_source or "none",
        )
        raise

    logger.info(
        "Invoice extraction completed: provider_attempted=gemini "
        "fallback_activated=false error_category=none http_status=none",
    )
    return extracted
