from datetime import date
import json
from typing import Optional

from .database import (
    connect,
    get_invoice,
    list_invoices_chronological,
    save_duplicate_analysis,
    save_duplicate_metadata,
)
from .validation import validate_invoice


def normalize(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    return " ".join(str(value).lower().strip().split())


def normalize_invoice_date(value: object) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def detect_duplicates(invoice_id: Optional[int], extracted: dict) -> tuple[str, list[dict]]:
    if invoice_id is None:
        return "no_duplicate", []
    current = get_invoice(invoice_id)
    if current is None:
        return "no_duplicate", []

    current_order = (current["created_at"], current["id"])
    earlier = [
        stored
        for stored in list_invoices_chronological()
        if (stored["created_at"], stored["id"]) < current_order
    ]
    return _match_earliest(extracted, earlier)


def _match_earliest(extracted: dict, earlier: list[dict]) -> tuple[str, list[dict]]:
    vendor = normalize(extracted.get("vendor"))
    number = normalize(extracted.get("invoice_number"))
    invoice_date = normalize_invoice_date(extracted.get("invoice_date"))
    total = extracted.get("total_amount")

    for stored in earlier:
        previous = json.loads(stored["extracted_json"])
        reasons: list[str] = []
        matches = 0

        if vendor and normalize(previous.get("vendor")) == vendor:
            matches += 1
            reasons.append("same vendor")
        if number and normalize(previous.get("invoice_number")) == number:
            matches += 1
            reasons.append("same invoice number")
        previous_invoice_date = normalize_invoice_date(previous.get("invoice_date"))
        if invoice_date is not None and previous_invoice_date == invoice_date:
            matches += 1
            reasons.append("same invoice date")
        if total is not None and previous.get("total_amount") is not None:
            if abs(float(total) - float(previous["total_amount"])) <= 0.01:
                matches += 1
                reasons.append("same total")

        if matches >= 3:
            candidate = {
                "invoice_id": stored["id"],
                "original_filename": stored["original_filename"],
                "match_count": matches,
                "reasons": reasons,
            }
            status = "exact_duplicate" if matches == 4 else "possible_duplicate"
            return status, [candidate]
    return "no_duplicate", []


def reconcile_duplicate_records():
    earlier: list[dict] = []
    for invoice in list_invoices_chronological():
        if invoice["extraction_method"] in ("failed", "processing"):
            continue

        if invoice["extraction_method"] != "gemini":
            earlier.append(invoice)
            continue

        extracted = json.loads(invoice["extracted_json"])
        duplicate_status, candidates = _match_earliest(extracted, earlier)
        warnings = validate_invoice(extracted)
        uncertain_fields = extracted.get("uncertain_fields") or []

        if warnings or uncertain_fields:
            review_status = "NEEDS HUMAN REVIEW"
        elif duplicate_status in ("exact_duplicate", "possible_duplicate"):
            review_status = "POSSIBLE DUPLICATE"
        else:
            review_status = "READY FOR HUMAN REVIEW"

        save_duplicate_analysis(
            invoice["id"],
            duplicate_status,
            candidates,
            warnings,
            review_status,
        )
        earlier.append(invoice)


def refresh_duplicate_metadata() -> int:
    refreshed = 0
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        invoices = conn.execute(
            "SELECT * FROM invoices ORDER BY created_at ASC, id ASC"
        ).fetchall()
        earlier: list[dict] = []

        for row in invoices:
            invoice = dict(row)
            if invoice["extraction_method"] in ("failed", "processing"):
                continue

            if invoice["extraction_method"] != "gemini":
                earlier.append(invoice)
                continue

            extracted = json.loads(invoice["extracted_json"])
            duplicate_status, candidates = _match_earliest(extracted, earlier)
            if not save_duplicate_metadata(
                conn,
                invoice["id"],
                duplicate_status,
                candidates,
            ):
                raise RuntimeError(
                    f"Could not refresh duplicate metadata for invoice {invoice['id']}."
                )
            refreshed += 1
            earlier.append(invoice)

    return refreshed
