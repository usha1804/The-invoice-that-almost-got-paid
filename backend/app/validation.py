from datetime import date
TOLERANCE = 0.01


def validate_invoice(extracted: dict) -> list[dict]:
    warnings: list[dict] = []

    def warn(code: str, message: str, field: str | None = None):
        warnings.append({"code": code, "field": field, "message": message})

    for field in ("vendor", "invoice_number", "invoice_date", "due_date", "subtotal", "tax", "total_amount"):
        value = extracted.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            warn("MISSING_REQUIRED_FIELD", f"{field.replace('_', ' ').title()} is missing.", field)

    invoice_date = extracted.get("invoice_date")
    due_date = extracted.get("due_date")
    if invoice_date:
        try:
            date.fromisoformat(invoice_date)
        except (TypeError, ValueError):
            warn("INVALID_INVOICE_DATE", "Invoice date is not a valid ISO date.", "invoice_date")
    if due_date:
        try:
            date.fromisoformat(due_date)
        except (TypeError, ValueError):
            warn("INVALID_DUE_DATE", "Due date is not a valid ISO date.", "due_date")
    if invoice_date and due_date:
        try:
            if date.fromisoformat(due_date) < date.fromisoformat(invoice_date):
                warn("DUE_BEFORE_INVOICE", "Due date is earlier than invoice date.", "due_date")
        except (TypeError, ValueError):
            pass

    items = extracted.get("line_items") or []
    if not items:
        warn("NO_LINE_ITEMS", "No line items were extracted.", "line_items")

    line_sum = 0.0
    for index, item in enumerate(items, start=1):
        quantity = item.get("quantity")
        unit_price = item.get("unit_price")
        line_total = item.get("line_total")
        description = item.get("description")
        if item.get("uncertain"):
            warn(
                "UNCERTAIN_LINE_ITEM",
                f"Line item {index} contains values that could not be read with confidence.",
                f"line_items.{index}",
            )
        if (
            description is None
            or not str(description).strip()
            or quantity is None
            or unit_price is None
            or line_total is None
        ):
            warn(
                "INCOMPLETE_LINE_ITEM",
                f"Line item {index} has missing description, quantity, unit price, or line total.",
                f"line_items.{index}",
            )
            continue
        expected = round(float(quantity) * float(unit_price), 2)
        if abs(expected - float(line_total)) > TOLERANCE:
            warn(
                "LINE_ITEM_ARITHMETIC",
                f"Line item {index} arithmetic does not match: quantity x unit price = {expected:.2f}, line total = {float(line_total):.2f}.",
                f"line_items.{index}.line_total",
            )
        line_sum += float(line_total)

    subtotal = extracted.get("subtotal")
    if subtotal is not None and items:
        if abs(round(line_sum, 2) - float(subtotal)) > TOLERANCE:
            warn(
                "SUBTOTAL_MISMATCH",
                f"Subtotal is {float(subtotal):.2f}, but line totals sum to {round(line_sum, 2):.2f}.",
                "subtotal",
            )

    tax = extracted.get("tax")
    total = extracted.get("total_amount")
    if subtotal is not None and tax is not None and total is not None:
        expected_total = round(float(subtotal) + float(tax), 2)
        if abs(expected_total - float(total)) > TOLERANCE:
            warn(
                "TOTAL_MISMATCH",
                f"Total is {float(total):.2f}, but subtotal plus tax equals {expected_total:.2f}.",
                "total_amount",
            )
    return warnings
