from typing import Optional

from pydantic import BaseModel, Field

from .models import ExtractedInvoice


class ExtractResponse(BaseModel):
    invoice_id: int
    original_filename: str
    extraction_method: str
    extracted: Optional[ExtractedInvoice]
    original_extracted: Optional[ExtractedInvoice]
    warnings: list[dict]
    duplicate_status: str
    duplicate_candidates: list[dict]
    review_status: str
    review_notes: str = ""
    reviewed: bool = False
    stored_filename: str
    created_at: str


class CorrectionRequest(BaseModel):
    extracted: ExtractedInvoice
    review_notes: str = Field(default="", max_length=5000)
    mark_reviewed: bool = False
