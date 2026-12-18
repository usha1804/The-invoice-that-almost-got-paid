import asyncio
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.gemini_extraction import DEFAULT_GEMINI_MODEL, create_client


def sanitize_message(message: str, api_key: str) -> str:
    sanitized = message.replace(api_key, "[REDACTED]") if api_key else message
    sanitized = re.sub(
        r"(?i)\b(authorization|x-goog-api-key|api[_-]?key)\b"
        r"\s*[:=]\s*(['\"]?)[^\s,;'\"]+",
        r"\1=[REDACTED]",
        sanitized,
    )
    sanitized = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [REDACTED]", sanitized)
    sanitized = re.sub(r"\bAIza[0-9A-Za-z_-]{20,}\b", "[REDACTED]", sanitized)
    sanitized = re.sub(
        r"([?&](?:key|api_key)=)[^&\s]+",
        r"\1[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(r"[A-Za-z0-9+/=_-]{120,}", "[REDACTED_DATA]", sanitized)
    return " ".join(sanitized.split())[:400] or "(empty)"


def exception_fields(error: Exception, api_key: str) -> tuple[str, str, str]:
    status = getattr(error, "status_code", None)
    if status is None:
        response = getattr(error, "response", None)
        status = getattr(response, "status_code", None)
    code = getattr(error, "code", None)
    http_status = status if status is not None else (
        code if isinstance(code, int) else "none"
    )
    provider_code = getattr(error, "status", None)
    if provider_code is None and code is not None and not isinstance(code, int):
        provider_code = code
    return (
        str(http_status),
        str(provider_code) if provider_code is not None else "none",
        sanitize_message(str(error), api_key),
    )


async def diagnose() -> int:
    load_dotenv(PROJECT_DIR / ".env")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("diagnostic_status=not_configured")
        print("GEMINI_API_KEY is missing from the root .env.")
        return 2

    model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    timeout = int(os.getenv("GEMINI_REQUEST_TIMEOUT_SECONDS", "120"))
    stage = "client_initialization"
    client = None
    async_client = None
    try:
        client = create_client(api_key, timeout)
        async_client = client.aio
        stage = "sdk_request"
        response = await asyncio.wait_for(
            async_client.interactions.create(
                model=model,
                input=[{"type": "text", "text": "Reply with exactly: GEMINI_OK"}],
                store=False,
                timeout=timeout,
            ),
            timeout=timeout + 5,
        )
        print("diagnostic_status=success")
        print(f"model={model}")
        print(f"response={response.output_text}")
        return 0
    except Exception as error:
        http_status, provider_code, message = exception_fields(error, api_key)
        print("diagnostic_status=failure")
        print(f"stage={stage}")
        print(f"model={model}")
        print("attempt=1")
        print(f"exception_class={type(error).__name__}")
        print(f"provider_code={provider_code}")
        print(f"http_status={http_status}")
        print(f"message={message}")
        return 1
    finally:
        if async_client is not None:
            await async_client.aclose()
        if client is not None:
            client.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(diagnose()))
