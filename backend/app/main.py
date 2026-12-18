import hashlib
import json
import logging
import os
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from dotenv import load_dotenv

from .database import (
    create_processing_invoice,
    fail_invoice_extraction,
    get_invoice,
    has_processing_file_hash,
    init_db,
    list_invoices,
    mark_invoice_processing,
    save_invoice_extraction,
    update_invoice,
)
from .duplicates import reconcile_duplicate_records
from .extraction import extract_invoice
from .gemini_extraction import GeminiExtractionFailure, safe_exception_message
from .schemas import CorrectionRequest, ExtractResponse
from .validation import validate_invoice

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent
load_dotenv(PROJECT_DIR / ".env")

UPLOAD_DIR = BACKEND_DIR / "uploads"
try:
    MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", "10485760"))
except ValueError as exc:
    raise RuntimeError("MAX_UPLOAD_BYTES must be a positive integer.") from exc
if MAX_UPLOAD_BYTES <= 0:
    raise RuntimeError("MAX_UPLOAD_BYTES must be a positive integer.")

logger = logging.getLogger(__name__)
ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
ACTIVE_EXTRACTIONS: set[int] = set()
ACTIVE_UPLOAD_HASHES: set[str] = set()

app = FastAPI(title="SmartDocs Invoice Review", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://the-invoice-that-almost-got-paid.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    init_db()


def response_for(invoice: dict) -> dict:
    extraction_pending = invoice["extraction_method"] in ("failed", "processing")
    extracted = (
        None
        if extraction_pending
        else json.loads(invoice["extracted_json"])
    )
    original_extracted_json = invoice["original_extracted_json"]
    return {
        "invoice_id": invoice["id"],
        "original_filename": invoice["original_filename"],
        "extraction_method": invoice["extraction_method"],
        "extracted": extracted,
        "original_extracted": (
            json.loads(original_extracted_json)
            if original_extracted_json
            else None
        ),
        "warnings": json.loads(invoice["warnings_json"]),
        "duplicate_status": invoice["duplicate_status"],
        "duplicate_candidates": json.loads(invoice["duplicate_candidates_json"]),
        "review_status": invoice["review_status"],
        "review_notes": invoice["review_notes"],
        "reviewed": bool(invoice["reviewed"]),
        "stored_filename": invoice["stored_filename"],
        "created_at": invoice["created_at"],
    }


def extraction_failure_response(invoice_id: int, failure: GeminiExtractionFailure):
    status_code = {
        "not_configured": 503,
        "invalid_credentials": 503,
        "unsupported_model": 503,
        "quota": 503,
        "transient_provider_error": 503,
        "network_error": 503,
        "timeout": 504,
        "unsupported_document": 415,
        "invalid_timeout_configuration": 500,
        "malformed_response": 502,
    }.get(failure.category, 502)
    if failure.category == "internal_error":
        status_code = 500
    user_messages = {
        "not_configured": "Gemini API credentials are not configured.",
        "invalid_credentials": "Gemini rejected the API credentials. Check the configured key and permissions.",
        "unsupported_model": "The configured Gemini model is unavailable to this API account.",
        "quota": "The Gemini API quota or rate limit has been reached. Try again later.",
        "transient_provider_error": "Gemini is temporarily unavailable or under high demand. Try again shortly.",
        "network_error": "SmartDocs could not connect to the Gemini API. Check the network and retry.",
        "timeout": "The Gemini request timed out. Retry the original document.",
        "unsupported_document": "Gemini could not process this document. Check that the original file is a supported PDF or image.",
        "malformed_response": "Gemini returned an invalid invoice response. Retry the original document.",
    }
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": user_messages.get(
                failure.category,
                "Gemini AI extraction failed. The original document was saved; "
                "resolve the issue and retry AI extraction.",
            ),
            "invoice_id": invoice_id,
            "extraction_method": "failed",
            "review_status": "AI EXTRACTION FAILED",
            "error_category": failure.category,
        },
    )


async def process_invoice_extraction(invoice_id: int, mime_type: str):
    invoice = get_invoice(invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    document_path = UPLOAD_DIR / invoice["stored_filename"]

    try:
        extracted = await extract_invoice(str(document_path), mime_type)
    except GeminiExtractionFailure as exc:
        fail_invoice_extraction(invoice_id, exc.category)
        return extraction_failure_response(invoice_id, exc)
    except Exception as exc:
        model = os.getenv("GEMINI_MODEL", "").strip() or "gemini-4-hydrogen"
        logger.error(
            "Unexpected AI extraction failure: error_category=internal_error "
            "exception_class=%s exception_message=%s provider_code=none "
            "http_status=none request_stage=invoice_extraction model=%s "
            "attempt=none",
            type(exc).__name__,
            safe_exception_message(exc, os.getenv("GEMINI_API_KEY", "").strip()),
            "".join(character for character in model if character.isprintable())[:100],
        )
        failure = GeminiExtractionFailure("internal_error")
        fail_invoice_extraction(invoice_id, failure.category)
        return extraction_failure_response(invoice_id, failure)

    extracted_dict = extracted.model_dump()
    warnings = validate_invoice(extracted_dict)
    review_status = (
        "NEEDS HUMAN REVIEW"
        if warnings or extracted.uncertain_fields
        else "READY FOR HUMAN REVIEW"
    )
    if not save_invoice_extraction(
        invoice_id,
        extracted_dict,
        warnings,
        review_status,
    ):
        logger.error(
            "AI extraction result could not be persisted: invoice_id=%s",
            invoice_id,
        )
        failure = GeminiExtractionFailure("persistence_error")
        fail_invoice_extraction(invoice_id, failure.category)
        return extraction_failure_response(invoice_id, failure)

    reconcile_duplicate_records()
    return response_for(get_invoice(invoice_id))


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/invoices/upload", response_model=ExtractResponse)
async def upload_invoice(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="The uploaded file has no filename.")
    original_filename = file.filename.replace("\\", "/").rsplit("/", 1)[-1]
    original_filename = "".join(char for char in original_filename if char.isprintable()).strip(" .")
    original_filename = original_filename[:255]
    if not original_filename:
        raise HTTPException(status_code=400, detail="The uploaded file has no usable filename.")

    extension = Path(original_filename).suffix.lower()
    expected_content_type = ALLOWED_EXTENSIONS.get(extension)
    if expected_content_type is None:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file type. Upload a PDF, JPG, JPEG, or PNG.",
        )
    if file.content_type not in (None, "", "application/octet-stream", expected_content_type):
        raise HTTPException(
            status_code=415,
            detail="The file extension and declared content type do not match.",
        )

    chunks = []
    size = 0
    while chunk := await file.read(64 * 1024):
        size += len(chunk)
        if size > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB upload limit.",
            )
        chunks.append(chunk)
    content = b"".join(chunks)
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    if extension == ".pdf":
        signature_matches = b"%PDF-" in content[:1024]
    elif extension in (".jpg", ".jpeg"):
        signature_matches = content.startswith(b"\xff\xd8\xff")
    else:
        signature_matches = content.startswith(b"\x89PNG\r\n\x1a\n")
    if not signature_matches:
        raise HTTPException(
            status_code=415,
            detail="The uploaded file contents do not match its file type.",
        )

    file_hash = hashlib.sha256(content).hexdigest()
    if file_hash in ACTIVE_UPLOAD_HASHES or has_processing_file_hash(file_hash):
        raise HTTPException(
            status_code=409,
            detail="This document is already being processed.",
        )

    ACTIVE_UPLOAD_HASHES.add(file_hash)
    stored_name = f"{uuid4().hex}{extension}"
    stored_path = UPLOAD_DIR / stored_name
    try:
        stored_path.write_bytes(content)
        invoice_id = create_processing_invoice(
            original_filename,
            stored_name,
            file_hash,
        )
        ACTIVE_EXTRACTIONS.add(invoice_id)
        return await process_invoice_extraction(invoice_id, expected_content_type)
    finally:
        ACTIVE_UPLOAD_HASHES.discard(file_hash)
        if "invoice_id" in locals():
            ACTIVE_EXTRACTIONS.discard(invoice_id)


@app.get("/api/invoices", response_model=list[ExtractResponse])
def invoices():
    return [response_for(invoice) for invoice in list_invoices()]


@app.get("/api/invoices/{invoice_id}", response_model=ExtractResponse)
def invoice_detail(invoice_id: int):
    invoice = get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return response_for(invoice)


@app.post("/api/invoices/{invoice_id}/retry-extraction")
async def retry_invoice_extraction(invoice_id: int):
    invoice = get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    if invoice_id in ACTIVE_EXTRACTIONS:
        raise HTTPException(
            status_code=409,
            detail="AI extraction is already processing this invoice.",
        )
    if invoice["extraction_method"] not in ("failed", "processing"):
        raise HTTPException(
            status_code=409,
            detail="Only failed or interrupted AI extractions can be retried.",
        )

    extension = Path(invoice["original_filename"]).suffix.lower()
    mime_type = ALLOWED_EXTENSIONS.get(extension)
    if mime_type is None:
        raise HTTPException(status_code=415, detail="The original file type is unsupported.")
    document_path = UPLOAD_DIR / invoice["stored_filename"]
    if not document_path.is_file():
        raise HTTPException(status_code=404, detail="Original document is missing.")
    if not mark_invoice_processing(invoice_id):
        raise HTTPException(
            status_code=409,
            detail="AI extraction is already processing this invoice.",
        )

    ACTIVE_EXTRACTIONS.add(invoice_id)
    try:
        return await process_invoice_extraction(invoice_id, mime_type)
    finally:
        ACTIVE_EXTRACTIONS.discard(invoice_id)


@app.get("/api/invoices/{invoice_id}/document")
def invoice_document(invoice_id: int):
    invoice = get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    path = UPLOAD_DIR / invoice["stored_filename"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="Original document is missing.")
    return FileResponse(path, filename=invoice["original_filename"])


@app.put("/api/invoices/{invoice_id}", response_model=ExtractResponse)
def save_corrections(invoice_id: int, request: CorrectionRequest):
    extracted_dict = request.extracted.model_dump()
    if not update_invoice(invoice_id, extracted_dict, request.review_notes, request.mark_reviewed):
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return response_for(get_invoice(invoice_id))
