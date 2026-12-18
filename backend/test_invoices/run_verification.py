import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from app.main import app


FIXTURES = sorted(Path(__file__).parent.glob("*.pdf"))
REQUIRED_FIXTURES = {
    "01_clean_correct.pdf",
    "02_missing_information.pdf",
    "03_incorrect_totals.pdf",
    "04_duplicate.pdf",
    "05_messy.pdf",
}
EXPECTED_FIELDS = {
    "01_clean_correct.pdf": {
        "vendor": "Acme Supplies",
        "invoice_number": "INV-1001",
        "invoice_date": "2026-01-10",
        "due_date": "2026-02-10",
        "line_items": [{"description": "Desk chair", "quantity": 2.0, "unit_price": 50.0, "line_total": 100.0}],
        "subtotal": 100.0,
        "tax": 20.0,
        "total_amount": 120.0,
    },
    "02_missing_information.pdf": {
        "vendor": "Northstar Services",
        "invoice_number": "INV-2002",
        "invoice_date": "2026-02-15",
        "due_date": None,
        "line_items": [{"description": "Consulting", "quantity": 5.0, "unit_price": 40.0, "line_total": 200.0}],
        "subtotal": 200.0,
        "tax": None,
        "total_amount": None,
    },
    "03_incorrect_totals.pdf": {
        "vendor": "Metro Print",
        "invoice_number": "INV-3003",
        "invoice_date": "2026-03-01",
        "due_date": "2026-02-20",
        "line_items": [{"description": "Printing", "quantity": 3.0, "unit_price": 30.0, "line_total": 90.0}],
        "subtotal": 90.0,
        "tax": 18.0,
        "total_amount": 99.0,
    },
    "04_duplicate.pdf": {
        "vendor": "Acme Supplies",
        "invoice_number": "INV-1001",
        "invoice_date": "2026-01-10",
        "due_date": "2026-02-10",
        "line_items": [{"description": "Desk chair", "quantity": 2.0, "unit_price": 50.0, "line_total": 100.0}],
        "subtotal": 100.0,
        "tax": 20.0,
        "total_amount": 120.0,
    },
    "05_messy.pdf": {
        "vendor": None,
        "invoice_number": "NS-7789",
        "invoice_date": None,
        "due_date": None,
        "line_items": [{"description": "Repair visit ...", "quantity": 1.0, "unit_price": 125.0, "line_total": 125.0}],
        "subtotal": None,
        "tax": 25.0,
        "total_amount": 150.0,
    },
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fixtures",
        nargs="+",
        choices=sorted(REQUIRED_FIXTURES),
        help="Run selected fixtures instead of all five.",
    )
    arguments = parser.parse_args()

    actual_fixtures = {fixture.name for fixture in FIXTURES}
    if actual_fixtures != REQUIRED_FIXTURES:
        raise RuntimeError(
            f"Expected exactly {sorted(REQUIRED_FIXTURES)}, found {sorted(actual_fixtures)}"
        )
    if not os.getenv("GEMINI_API_KEY", "").strip():
        raise SystemExit(
            "Live fixture verification requires GEMINI_API_KEY in the private root "
            ".env. No fixture was uploaded and no API request was made."
        )

    results = []
    selected_names = set(arguments.fixtures or REQUIRED_FIXTURES)
    with tempfile.TemporaryDirectory(prefix="smartdocs-verification-") as directory:
        temporary_root = Path(directory)
        with (
            patch("app.database.DB_PATH", temporary_root / "verification.db"),
            patch("app.main.UPLOAD_DIR", temporary_root / "uploads"),
            TestClient(app) as client,
        ):
            for fixture in FIXTURES:
                if fixture.name not in selected_names:
                    continue
                with fixture.open("rb") as handle:
                    response = client.post(
                        "/api/invoices/upload",
                        files={"file": (fixture.name, handle, "application/pdf")},
                    )
                body = response.json()
                results.append({
                    "fixture": fixture.name,
                    "expected_important_fields": EXPECTED_FIELDS[fixture.name],
                    "status_code": response.status_code,
                    "invoice_id": body.get("invoice_id"),
                    "created_at": body.get("created_at"),
                    "extraction_method": body.get("extraction_method"),
                    "review_status": body.get("review_status"),
                    "human_review_required": body.get("review_status") in (
                        "READY FOR HUMAN REVIEW",
                        "NEEDS HUMAN REVIEW",
                        "POSSIBLE DUPLICATE",
                    ),
                    "extracted": {
                        key: body.get("extracted", {}).get(key)
                        for key in (
                            "vendor",
                            "invoice_number",
                            "invoice_date",
                            "due_date",
                            "line_items",
                            "subtotal",
                            "tax",
                            "total_amount",
                        )
                    },
                    "validation_warnings": body.get("warnings", []),
                    "duplicate_result": {
                        "status": body.get("duplicate_status"),
                        "candidates": body.get("duplicate_candidates"),
                    },
                })
                if response.status_code != 200:
                    results[-1]["failure_category"] = body.get(
                        "error_category", "request_failed"
                    )
                    results[-1]["extraction_mistakes"] = []
                    results[-1]["mistake_check"] = (
                        "No extracted fields were available because AI extraction failed."
                    )

    for result in results:
        if result["status_code"] != 200:
            continue
        expected = result["expected_important_fields"]
        actual = result["extracted"]
        mistakes = []
        for field, expected_value in expected.items():
            if field == "line_items":
                actual_items = actual.get("line_items") or []
                if len(actual_items) != len(expected_value):
                    mistakes.append({
                        "field": field,
                        "expected": expected_value,
                        "actual": actual_items,
                    })
                    continue
                for index, expected_item in enumerate(expected_value):
                    for item_field, item_value in expected_item.items():
                        if actual_items[index].get(item_field) != item_value:
                            mistakes.append({
                                "field": f"{field}.{index}.{item_field}",
                                "expected": item_value,
                                "actual": actual_items[index].get(item_field),
                            })
            elif actual.get(field) != expected_value:
                mistakes.append({
                    "field": field,
                    "expected": expected_value,
                    "actual": actual.get(field),
                })
        result["extraction_mistakes"] = mistakes
        result["mistake_check"] = (
            "Compared expected values with API output; investigate each listed mismatch against the PDF."
        )

    failed_fixtures = [
        result for result in results if result["status_code"] != 200
    ]
    if failed_fixtures:
        print(json.dumps(results, indent=2))
        failures = ", ".join(
            f"{result['fixture']} (HTTP {result['status_code']}, "
            f"{result.get('failure_category', 'request_failed')})"
            for result in failed_fixtures
        )
        raise RuntimeError(f"Gemini extraction failed for: {failures}")

    by_name = {result["fixture"]: result for result in results}
    if set(by_name) != REQUIRED_FIXTURES:
        print(json.dumps(results, indent=2))
        mismatches = [
            f"{result['fixture']}: {result['extraction_mistakes']}"
            for result in results
            if result["extraction_mistakes"]
        ]
        if mismatches:
            raise AssertionError("Fixture extraction mismatches: " + "; ".join(mismatches))
        return

    clean = by_name["01_clean_correct.pdf"]
    missing = by_name["02_missing_information.pdf"]
    incorrect = by_name["03_incorrect_totals.pdf"]
    duplicate = by_name["04_duplicate.pdf"]
    messy = by_name["05_messy.pdf"]

    if clean["review_status"] != "READY FOR HUMAN REVIEW":
        raise AssertionError("The clean original invoice should be ready for human review.")
    if clean["duplicate_result"]["status"] != "no_duplicate":
        raise AssertionError("The first clean invoice must not be a duplicate.")
    if not any(
        warning["code"] == "MISSING_REQUIRED_FIELD"
        for warning in missing["validation_warnings"]
    ):
        raise AssertionError("The missing-information fixture should be flagged.")
    incorrect_codes = {
        warning["code"] for warning in incorrect["validation_warnings"]
    }
    if not {"TOTAL_MISMATCH", "DUE_BEFORE_INVOICE"}.issubset(incorrect_codes):
        raise AssertionError("Incorrect totals and date ordering should both be flagged.")
    candidates = duplicate["duplicate_result"]["candidates"]
    if (
        duplicate["review_status"] != "POSSIBLE DUPLICATE"
        or duplicate["duplicate_result"]["status"] != "exact_duplicate"
        or len(candidates) != 1
        or candidates[0]["invoice_id"] != clean["invoice_id"]
        or candidates[0]["invoice_id"] == duplicate["invoice_id"]
    ):
        raise AssertionError("The duplicate should reference only the earlier clean invoice.")
    if messy["review_status"] != "NEEDS HUMAN REVIEW" or not messy["validation_warnings"]:
        raise AssertionError("The messy fixture should remain flagged for human review.")

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
