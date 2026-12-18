# Verification Log

## Current Gemini-only verification

The current application uses Gemini as its only invoice extraction engine. The fixture and fallback results below are retained as a historical record from the earlier deterministic-extraction version; they are not evidence of current AI extraction behavior.

- Gemini SDK tests use mocked responses only. No paid API request is made by the automated test suite.
- A live Gemini fixture run requires a personal `GEMINI_API_KEY` in the root `.env`; the verification script refuses to upload fixtures when the key is absent.
- Current backend tests passed (`33 passed, 8 warnings`); the frontend production build passed (`vite build`).
- A live request for `01_clean_correct.pdf` was attempted using the locally configured key. It returned no invoice data; safe logs reported an application-deadline timeout followed by an SDK-request timeout, with no HTTP status. The fixture run was stopped after repeated timeouts; no successful live extraction is claimed. This establishes that the request did not complete within the configured 120-second deadline, but does not establish whether the provider, network path, model latency, or account-specific access caused the delay.
- The supplied earlier timeout log did not identify whether its old 30-second SDK timeout or 35-second application deadline fired. The installed SDK's generated Interactions client also retries some HTTP failures by default. SDK retries are now disabled (`attempts=1`) so only the application-level retry runs: at most two total attempts for transient failures. The request timeout is configurable (default 120 seconds, bounded to 10–300), with a five-second application guard.
- Remaining unverified: live model availability for a particular API project, actual extraction accuracy on the five fixtures, image-only/scanned document accuracy, and production-scale latency. Inline document input remains subject to the 10 MiB application upload limit.

### Live fixture attempt record

- **Filename:** `01_clean_correct.pdf` (first fixture in the verification script)
- **Expected important fields:** Acme Supplies; invoice `INV-1001`; invoice date `2026-01-10`; due date `2026-02-10`; two Desk chairs at 50.00 each; subtotal 100.00; tax 20.00; total 120.00.
- **Actual extracted fields:** None returned.
- **Extraction method:** Gemini was attempted; no successful extraction method was persisted in the verification output.
- **Validation warnings / duplicate result:** Not available because no extraction response was received.
- **Human review:** Extraction failure requires retry; the live run did not return a final invoice response.
- **Mistakes checked against source:** Not assessable without extracted values.
- **Result:** Failed live request. Safe diagnostics reported timeout without an HTTP status. The fixture run was interrupted and its temporary database was removed; final persisted state was not verified. No live success is claimed.

The first live attempt occurred before disabling the SDK's default retries. A second verification invocation started with the new bounded-retry configuration but was stopped while its first fixture request was still in flight; no response was captured, so this does not verify a successful or failed provider result under the new configuration.

## Verification environment

- Verification date: 2026-12-17
- Backend: FastAPI on Python 3.12
- Extraction: historical deterministic version; no LLM API key was configured
- OCR: Tesseract was not installed during that historical run
- Upload method: actual PDFs uploaded through the FastAPI TestClient
- Database: the final five-fixture replay used a temporary SQLite database; the existing application database and invoice history were preserved

## Test fixtures

The generated fixtures are in [backend/test_invoices](../backend/test_invoices).

### TEST-01 - Clean invoice

- **Invoice description:** Text-based PDF with Acme Supplies, invoice INV-1001, valid dates, one correct line item, subtotal, tax and total.
- **Expected extracted values:** Vendor Acme Supplies; invoice INV-1001; dates 2026-01-10 and 2026-02-10; quantity 2, unit price 50.00, line total 100.00; subtotal 100.00; tax 20.00; total 120.00.
- **Actual extracted values:** All expected values matched.
- **Validation results:** No warnings.
- **Errors or missing fields:** None.
- **Duplicate detection:** No duplicate.
- **Manual verification:** The generated PDF text was inspected and matched against API output.
- **Final result:** PASS.

### TEST-02 - Missing information

- **Invoice description:** Text-based PDF without due date, tax and total.
- **Expected extracted values:** Due date, tax and total should remain null; all available fields should be extracted.
- **Actual extracted values:** Vendor Northstar Services, invoice INV-2002, invoice date 2026-02-15, line item 5 x 40.00 = 200.00, subtotal 200.00; due date/tax/total null.
- **Validation results:** Missing due date, tax and total warnings.
- **Errors or missing fields:** Due date, tax and total were missing.
- **Duplicate detection:** No duplicate.
- **Manual verification:** PDF text was compared with the response JSON.
- **Final result:** PASS: missing values were not invented.

### TEST-03 - Incorrect totals

- **Invoice description:** Text-based PDF with a due date before the invoice date and a total inconsistent with subtotal plus tax.
- **Expected extracted values:** Extracted values should be retained while validation independently flags both problems.
- **Actual extracted values:** Vendor Metro Print, invoice INV-3003, invoice date 2026-03-01, due date 2026-02-20, subtotal 90.00, tax 18.00, total 99.00.
- **Validation results:** `DUE_BEFORE_INVOICE` and `TOTAL_MISMATCH` (`108.00` expected).
- **Errors or missing fields:** Incorrect total and date relationship.
- **Duplicate detection:** No duplicate.
- **Manual verification:** Calculations were checked by hand: 90.00 + 18.00 = 108.00.
- **Final result:** PASS.

### TEST-04 - Duplicate invoice

- **Invoice description:** Repeat of TEST-01 with the same vendor, invoice number, date and total.
- **Expected extracted values:** Match TEST-01.
- **Actual extracted values:** Vendor Acme Supplies, invoice INV-1001, 2026-01-10, due 2026-02-10, total 120.00.
- **Validation results:** No calculation warnings.
- **Errors or missing fields:** None.
- **Duplicate detection:** `exact_duplicate`, candidate invoice ID 1, same vendor, number, date and total.
- **Manual verification:** API candidate reasons were compared with invoice IDs 1 and 4.
- **Final result:** PASS.

### TEST-05 - Messy invoice

- **Invoice description:** Poorly structured text-based PDF with shorthand labels and mixed text.
- **Expected extracted values:** Invoice NS-7789 and line item should be extracted where possible; uncertain fields should remain null or be flagged.
- **Actual extracted values:** Vendor null, invoice NS-7789, invoice/due dates null, line item 1 x 125.00 = 125.00, subtotal null, tax 25.00, total 150.00.
- **Validation results:** Missing vendor, invoice date, due date and subtotal warnings.
- **Errors or missing fields:** Vendor and dates were not extracted; subtotal was missing. The messy shorthand date was not parsed.
- **Duplicate detection:** No duplicate.
- **Manual verification:** The source text was checked manually against the response.
- **Final result:** PARTIAL PASS - demonstrates graceful uncertainty rather than invented fields.

## Automated test result

Command:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

Final audit test result: `17 passed`.

Additional duplicate tests verify that the earliest valid invoice remains ready for human review, later and repeated uploads refer to that earliest record only, an invoice never matches itself, timestamp then ID controls chronological order, validation warnings take priority, and existing records are reconciled without deleting invoice rows or document references.

No accuracy percentage is claimed because OCR and external-LLM evaluation were not available.

## Final audit rerun

- The five named fixture PDFs were submitted through the FastAPI upload route using a temporary SQLite database and temporary upload directory.
- The clean invoice was `READY FOR HUMAN REVIEW`; missing information, incorrect totals/date ordering and the messy invoice remained `NEEDS HUMAN REVIEW`.
- The later duplicate was `POSSIBLE DUPLICATE` and referenced only earlier invoice ID 1 (`01_clean_correct.pdf`); it did not match itself.
- `GET /api/health` returned HTTP 200. CORS preflight from `http://127.0.0.1:5173` passed in the backend tests.
- The backend suite completed with `17 passed` (8 deprecation warnings from FastAPI/third-party dependencies). The frontend production build completed successfully, and the development server returned HTTP 200 during a temporary smoke check.
- The live database retained all 14 invoice rows and all 14 referenced upload documents. Two confirmed unreferenced synthetic API-test PDFs were removed during cleanup.
- Tesseract OCR and LLM extraction were not available and were not claimed as verified.

## Gemini-only verification details

- Verification date: 2026-12-18
- The fixture output above is historical and was produced by deterministic extraction before the AI-only change; it is not current Gemini evidence.
- `google-genai` SDK integration uses the official Interactions API with a schema-constrained JSON response. PDF and image bytes are supplied using the SDK's documented inline document/image input.
- A local API key was configured for the attempted live fixture request; its value is not recorded. No live Gemini result is claimed.
- New automated test cases use a mocked Gemini client; they do not call the paid API.
- Backend tests: `33 passed, 8 warnings`. Frontend production build: passed.
- The five-fixture deterministic replay described earlier is historical: all five uploads used the retired extractor. It does not validate current Gemini behavior. The current live run attempted the first fixture but timed out and did not complete.
- Health endpoint is covered by the passing backend API test suite; no separate running-server smoke probe was made.
- The backend loads `.env` from the absolute project-root path. The current live verification used the locally configured key; the key value was not read into logs or recorded here.

### Repeatable fixture verification

Run `.\.venv\Scripts\python.exe backend\test_invoices\run_verification.py` from the repository root with a personal `GEMINI_API_KEY` in the private root `.env`. Without a key, the script stops before uploading any fixture or making a request. With a key, it sends the five PDFs to Gemini and may consume quota. Never put a real key in this log or in test configuration.

The script prints, per fixture, the expected important fields, actual fields, extraction method, validation warnings, duplicate result, human-review requirement, and any mismatches. Check mismatches against the PDF itself before calling them extraction errors; dates in `05_messy.pdf` are particularly ambiguous. The live run was attempted but did not complete.

### Post-change checks

| Check | Result |
|---|---|
| Mocked Gemini PDF/image response, timeout, invalid credentials, quota error, malformed JSON | Covered by tests; passed |
| No-key behavior | Covered by tests; fails extraction safely, retains the source, and does not invoke another extractor |
| Validation, duplicate detection, additive legacy SQLite migration | Covered by tests; passed |
| Five fixture replay after AI-only change | Attempted with the local key; `01_clean_correct.pdf` timed out before extracted output, so the five-fixture run did not complete |
| Frontend production build after AI-only change | Passed (`vite build`) |
| Backend health after integration | Health route test passed |
| Live Gemini extraction | Attempted; request timed out without extracted output or HTTP status; no successful live extraction |
| Scanned/image-only invoice accuracy | Not verified against a live Gemini model |

## Latest live Gemini diagnostics

The results below supersede the earlier live-test status above. The checks were run on 2026-12-18 using the locally configured key; no credential value was printed or recorded.

| Check | Result |
|---|---|
| Text-only Interactions request | Succeeded. The configured `gemini-4-hydrogen` model returned `GEMINI_OK`. |
| API account model listing | Listed `models/gemini-4-hydrogen`; its `supported_actions` metadata showed `generateContent`, `countTokens`, and `batchGenerateContent`. Independent successful Interactions calls below confirmed actual access through that API. |
| Minimal PDF input | Succeeded using `01_clean_correct.pdf`, `application/pdf`, and the same inline `document` data format used by the app. |
| `01_clean_correct.pdf` structured extraction | Succeeded on a subsequent attempt; ready for human review, no validation warnings. |
| `02_missing_information.pdf` structured extraction | Succeeded on a subsequent attempt; missing due date, tax, and total were flagged. |
| `03_incorrect_totals.pdf` structured extraction | Succeeded; the due-date ordering and total mismatch were flagged. |
| `04_duplicate.pdf` structured extraction | Not completed. Repeated high-demand/timeouts were followed by HTTP 429 `RateLimitError` (`too_many_requests`); the account reported its free-tier daily limit and a retry delay. |
| `05_messy.pdf` structured extraction | Succeeded; missing subtotal and non-ISO dates were flagged. |

The observed transient provider exception was `InternalServerError`, HTTP 503, with the sanitized message that `gemini-4-hydrogen` was experiencing high demand; another attempt raised `APITimeoutError` with “Request timed out. This is a client-side timeout.” The final duplicate-fixture attempt raised `RateLimitError`, HTTP 429. These responses identify provider capacity/quota, not an SDK request-format or PDF MIME failure. A 503 is now returned as HTTP 503 with a retry-safe message; a 429 quota response is not automatically retried. The API request diagnostics preserve safe exception details and redact credentials.

The `05_messy.pdf` request returned extraction data but differed from some expected fixture values (including vendor/date fields); its warnings left it in human review. A successful provider response is not evidence that ambiguous fields were extracted accurately.

Automated backend tests are mocked and make no live requests. The live checks above are separate and may consume quota. To rerun all fixtures, run `.\.venv\Scripts\python.exe backend\test_invoices\run_verification.py`; select a subset with `--fixtures <fixture.pdf> ...`.

## Gemini 3.5 Flash-Lite switch

On 2026-12-18, the root `.env` model setting was changed to `gemini-3.5-flash-lite`; the API key and SDK were not changed. Google's official model page lists PDF input and structured outputs for this model, and the API account's model listing returned `models/gemini-3.5-flash-lite`. A live text-only Interactions request returned `GEMINI_OK`.

A live structured extraction of `01_clean_correct.pdf` then completed with HTTP 200 and `extraction_method=gemini`. The returned values matched the fixture: vendor `Acme Supplies`, invoice `INV-1001`, invoice date `2026-01-10`, due date `2026-02-10`, one Desk chair line item (quantity 2, unit price 50, line total 100), subtotal 100, tax 20, and total 120. Validation warnings were empty and the invoice was marked ready for human review. The live verification uses a temporary database and upload directory; it does not modify existing application invoices or source fixture files.

The backend automated suite passed (`46 passed, 8 third-party/FastAPI deprecation warnings`) after the model switch. The model/API response evidence is specific to the tested account and time; it does not guarantee future quota availability.

## Continued Gemini 3.5 Flash-Lite fixture verification

Verification date: 2026-12-18. Model was confirmed as `gemini-3.5-flash-lite`; API key and SDK were unchanged. The existing live runner used temporary database/upload storage, leaving application invoices and source fixtures untouched. `01_clean_correct.pdf` was processed first as the duplicate baseline, followed by all four requested fixtures. Each call completed with HTTP 200 and `extraction_method=gemini`; there were no provider errors, timeouts, 429s, or 503s in this run.

| Fixture | Expected values from fixture mapping | Actual Gemini-extracted values | Validation warnings | Duplicate result | Status |
|---|---|---|---|---|---|
| `01_clean_correct.pdf` (baseline) | Acme Supplies; `INV-1001`; invoice `2026-01-10`; due `2026-02-10`; Desk chair, 2 × 50 = 100; subtotal 100; tax 20; total 120 | Acme Supplies; `INV-1001`; invoice `2026-01-10`; due `2026-02-10`; Desk chair, 2 × 50 = 100; subtotal 100; tax 20; total 120 | None | `no_duplicate` | Pass; clean baseline for duplicate comparison |
| `02_missing_information.pdf` | Northstar Services; `INV-2002`; invoice `2026-02-15`; due date absent; Consulting, 5 × 40 = 200; subtotal 200; tax and total absent | Northstar Services; `INV-2002`; invoice `2026-02-15`; due `null`; Consulting, 5 × 40 = 200; subtotal 200; tax `null`; total `null` | `MISSING_REQUIRED_FIELD`: `due_date`, `tax`, `total_amount` | `no_duplicate` | Pass; expected missing fields were flagged |
| `03_incorrect_totals.pdf` | Metro Print; `INV-3003`; invoice `2026-03-01`; due `2026-02-20`; Printing, 3 × 30 = 90; subtotal 90; tax 18; total 99 | Metro Print; `INV-3003`; invoice `2026-03-01`; due `2026-02-20`; Printing, 3 × 30 = 90; subtotal 90; tax 18; total 99 | `DUE_BEFORE_INVOICE`; `TOTAL_MISMATCH` (99 vs 108) | `no_duplicate` | Pass; both expected validation warnings were raised |
| `04_duplicate.pdf` | Acme Supplies; `INV-1001`; invoice `2026-01-10`; due `2026-02-10`; Desk chair, 2 × 50 = 100; subtotal 100; tax 20; total 120 | Acme Supplies; `INV-1001`; invoice `2026-01-10`; due `2026-02-10`; Desk chair, 2 × 50 = 100; subtotal 100; tax 20; total 120 | None | `exact_duplicate`; candidate invoice ID 1 (`01_clean_correct.pdf`), 4 matching fields: vendor, invoice number, invoice date, total | Pass; duplicate correctly linked to the isolated-run baseline |
| `05_messy.pdf` | Historical expected-value mapping says vendor/date/due date absent; invoice `NS-7789`; “Repair visit ...”, quantity 1, unit/line total 125; subtotal absent; tax 25; total 150 | `NORTHSTAR`; `NS-7789`; invoice date `12/03/2026`; due `03/25/2026`; “Repair visit”, quantity 1, unit/line total 125; subtotal `null`; tax 25; total 150 | `MISSING_REQUIRED_FIELD`: `subtotal`; `INVALID_INVOICE_DATE`; `INVALID_DUE_DATE` | `no_duplicate` | Extraction succeeded and fields are supported by the generated PDF text. The strict comparison against the historical mapping differs for vendor, dates, and the line-item ellipsis; the mapping says absent despite source text showing `NORTHSTAR`, `Dated 12/03/2026`, and `Pay by 03/25/2026`. Human review remains required. |

The fixture text is authored in `backend/test_invoices/make_fixtures.py`. The `05_messy.pdf` mapping is not aligned with that source text for its vendor and date fields; its dates are present but non-ISO, so the validator correctly flags their format. The model preserved the printed date strings and extracted the printed vendor. The omitted ellipsis in its line-item description is a small extraction fidelity difference. This fixture is therefore a successful provider extraction, but not a strict match to every value in the historical expected mapping.

Backend tests were run using `python -m pytest backend/tests -q`: `46 passed, 8 warnings` (FastAPI/third-party deprecations). No real API request is made by this automated suite.

## Browser verification — persisted invoice IDs 27, 28, 30, 31, and 32

These are actual browser observations of persisted application invoices, not the isolated live fixture runner above. The isolated runner uses a temporary database and its own IDs; its output must not be conflated with these browser record IDs. Values below are recorded as displayed/reported in the browser. No unstated date or field values have been inferred.

| Invoice ID | File | Browser-extracted values | Validation warnings | Duplicate result | Browser verification result |
|---|---|---|---|---|---|
| 27 | `01_clean_correct.pdf` | Acme Supplies; `INV-1001`; invoice `10-01-2026`; due `10-02-2026`; Desk chair, quantity 2, unit price 50, line total 100; subtotal 100; tax 20; total 120 | None | Possible duplicate of ID 1 | Extraction displayed; duplicate flag retained for human review |
| 28 | `02_missing_information.pdf` | Northstar Services; `INV-2002`; invoice `15-02-2026`; due date, tax, and total missing; Consulting, quantity 5, unit price 40, line total 200 | Three `MISSING_REQUIRED_FIELD` warnings: due date, tax, total | Possible duplicate of ID 2 | Extraction displayed with missing-field warnings |
| 30 | `03_incorrect_totals.pdf` | Metro Print; `INV-3003`; invoice `01-03-2026`; due `20-02-2026`; Printing, quantity 3, unit price 30, line total 90; subtotal 90; tax 18; total 99 | `DUE_BEFORE_INVOICE`; `TOTAL_MISMATCH` (expected arithmetic total 108) | Possible duplicate of ID 3 | One transient Gemini HTTP 503 was retried successfully; extraction then displayed with both warnings |
| 31 | `04_duplicate.pdf` | Acme Supplies; `INV-1001`; invoice `10-01-2026`; due `10-02-2026`; Desk chair, quantity 2, unit price 50, line total 100; subtotal 100; tax 20; total 120 | None | Possible duplicate of ID 1; match reasons: vendor, invoice number, invoice date, total | Extraction displayed; duplicate flag retained for human review |
| 32 | `05_messy.pdf` | `NORTHSTAR`; `NS-7789`; invoice and due dates displayed in `dd-mm-yyyy` format (specific displayed strings not recorded here); Repair visit, quantity 1, unit price 125, line total 125; subtotal missing; tax 25; total 150 | `MISSING_REQUIRED_FIELD`; `INVALID_INVOICE_DATE`; `INVALID_DUE_DATE` | Possible duplicate of ID 19, matched on vendor, invoice number, invoice date, total | Extraction displayed with warnings. The invalid displayed date makes the duplicate match uncertain and requires human verification. |

### Invoice ID 29 — stale running model and subsequent success

The initial extraction attempt for invoice ID 29 failed with category `quota`. The running Uvicorn process issued the request to `gemini-4-hydrogen`, although the root `.env` had already been changed to `gemini-3.5-flash-lite`: Uvicorn had started before that configuration change and had not been restarted. The sanitized provider error was `RateLimitError`, provider code `too_many_requests`, HTTP 429, stage `sdk_request`, attempt 1, non-retryable. After restarting Uvicorn with the Flash Lite configuration, a subsequent extraction for ID 29 succeeded. The field-level output for that success was not included in the browser observations recorded in this section.

The invoice 29 failure and subsequent success are preserved as runtime/browser history. They are separate from the temporary-database isolated fixture runs and from the later persisted browser records listed above.

## Duplicate date-matching correction and safe metadata refresh

Verification date: 2026-12-18. The earlier duplicate explanation for invoice ID 32 incorrectly included invoice date as a matching signal. The cause was that identical non-empty date strings were counted without confirming that either date was valid. Thus, identical malformed dates could incorrectly strengthen a duplicate match.

Date matching now requires both invoice dates to parse as valid dates and compares their normalized date values. Missing, blank, malformed, and otherwise invalid dates do not count as matching signals. This also allows equivalent valid date representations supported by the parser to match.

Regression and suite results:

- Duplicate tests: `15 passed`.
- Full backend test suite: `51 passed, 8 warnings`. The warnings are existing deprecations from FastAPI and third-party dependencies; no test failures occurred.

The safe refresh was run twice against the existing database. All 31 invoice records and their IDs were preserved; six Gemini records were recalculated on each run. Both runs produced identical duplicate metadata. Invoice ID 32 is classified as `possible_duplicate` of ID 19, based only on matching vendor, invoice number, and total (three signals); neither invalid date counted as a match. The existing browser verification row above is retained as historical evidence of the prior explanation, not the corrected match rationale.

The refresh changed only duplicate status and candidate metadata. No extracted invoice data or original documents, validation warnings, review notes, review status, or review history were changed.
