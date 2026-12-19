# The Invoice That Almost Got Paid: Surapally Usha

## The problem, in my words
The council accounts team receives PDF and scanned supplier invoices and has to retype fields into a payment system. Manual transcription creates data errors, and one invoice was paid twice.

This application gives a clerk a review workspace that uploads a document, extracts invoice fields, runs calculation and date checks, compares the invoice with stored records, and requires explicit human review. It does not approve or initiate payment.

## Questions I asked (and the answers), and questions I'd still ask
No council representative was available to answer the challenge questions during this implementation. The question and assumption record is in [QUESTIONS_AND_ASSUMPTIONS.md](docs/QUESTIONS_AND_ASSUMPTIONS.md).

Questions still requiring council answers include:

- Which invoice formats and languages must be supported?
- What duplicate-payment policy should apply and what evidence should confirm a duplicate?
- Is purchase-order matching required?
- What rounding tolerance and retention period should be used?
- Which payment system receives approved invoices?

## Assumptions I made

- PDF, JPG, JPEG and PNG documents are in scope.
- The MVP serves one local council workstation rather than a shared multi-user deployment.
- Gemini is the only active invoice extraction engine; missing credentials or provider failures leave the original document saved and extraction marked failed.
- A 1-cent tolerance (`0.01`) is used for arithmetic comparisons.
- Four matching fields (vendor, invoice number, invoice date and total) produce an exact-duplicate candidate; three produce a possible duplicate. Only earlier invoices are considered, and the earliest matching invoice is shown as the reference.
- Upload, extraction, correction and marking reviewed are not payment approval.
- Documents are stored locally under `backend/uploads/` with SQLite metadata.

These assumptions can be reviewed and changed when council policy is available.

## What I built and how to run it

### Prerequisites

- Python 3.12
- Node.js 22 or a compatible supported Node.js release
- A personal Google Gemini API key is required to extract invoices. The application starts without one, but uploads remain in a retryable failure state until a key is configured.

### Install
The following commands use Windows PowerShell.

```
# Run these commands from the repository root.

py -3.12 -m venv .venv

.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

Push-Location .\frontend
npm.cmd install
Pop-Location
```

### Environment configuration
Create `.env` from the example only if it does not already exist. This preserves an existing private configuration:

```
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
} else {
    Write-Host ".env already exists; leaving it unchanged."
}
```

Set values in the root `.env` only; do not put credentials in the frontend or commit `.env` or API keys. The backend loads `.env` using its absolute project path, regardless of the backend process's working directory. The API key is optional at startup, but necessary for invoice extraction. To enable it, edit the private root `.env` and set `GEMINI_API_KEY` to your own key. Set `GEMINI_MODEL` to a model available to your Google AI project; blank uses `gemini-4-hydrogen`. `GEMINI_REQUEST_TIMEOUT_SECONDS` defaults to 120 and accepts 10–300 seconds; only transient provider failures are retried, at most once. `MAX_UPLOAD_BYTES` defaults to 10 MiB. Consult Google's [model catalog](https://aistudio.google.com/docs/models), [Interactions API](https://aistudio.google.com/docs/interactions-overview), and [document-processing guide](https://aistudio.google.com/docs/document-processing).

Run `.\.venv\Scripts\python.exe backend\test_invoices\diagnose_gemini.py` from the repository root for a text-only connectivity check. It loads the root `.env`, uses the configured model, and sends a fixed prompt without reading or uploading an invoice. `backend\test_invoices\run_verification.py` performs live fixture extraction and may consume API quota; pass `--fixtures <fixture.pdf> ...` to select fixtures.

Successful Gemini responses are validated and saved as extraction method **Gemini AI**. If the key is missing or Gemini fails, SmartDocs does not substitute extracted values: it saves the uploaded original, marks extraction as failed, and offers **Retry AI Extraction** after the configuration/provider issue is fixed. Processing and failure are not approval or payment states. The document is sent to Google's Gemini API; do not use this with documents your privacy or retention policy prohibits sending to that provider. Cloning the repository does not provide an API key—each developer, reviewer, or company must configure its own.

The backend logs the configured model, provider attempt, request stage, exception class, sanitized exception message, provider code/status, timeout source, and whether extraction failed. It never logs the key or invoice contents. The frontend receives a category-specific safe message, not provider error text or credentials.

### Backend startup
Open a PowerShell terminal at the repository root:

```
cd .\backend

..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```
Keep this terminal open while using the application.

API documentation: [http://127.0.0.1:8001/docs](http://127.0.0.1:8001/docs)

Health check: [http://127.0.0.1:8001/api/health](http://127.0.0.1:8001/api/health)

### Frontend startup
Open a second PowerShell terminal at the repository root:

```
cd .\frontend

npm.cmd run dev
```
Open [http://127.0.0.1:5173](http://127.0.0.1:5173) in your browser.

### Architecture and design choices

- React/Vite/Tailwind provides the clerk-facing dashboard and editable review forms.
- FastAPI/Pydantic provide typed API boundaries and correction validation.
- Google's official `google-genai` SDK requests schema-constrained extraction using Gemini's Interactions API. The actual uploaded PDF or JPG/PNG image is sent to Gemini; there is no deterministic or OCR extraction alternative.
- The request deadline is configurable. Transient errors receive at most one bounded retry; invalid credentials, unsupported models and malformed responses fail without retry.
- SQLite stores invoice metadata, extracted JSON, warnings, duplicate candidates and human-review state.
- The first extraction is retained separately from editable review corrections.
- Extraction, validation and duplicate detection are separate backend modules.
- Uploaded documents are stored outside source control under `backend/uploads/`.

### Known limitations

- Earlier Gemini 4 Hydrogen attempts included provider high-demand and quota failures. The invoice ID 29 quota failure came from an already-running backend process that had not reloaded the `.env` model change and was still using Hydrogen. After restarting with Gemini 3.5 Flash Lite, a real text-only check, minimal PDF check, and isolated structured extraction of all five fixtures succeeded. The isolated run used temporary database and upload storage; its results are distinct from persisted browser records. The messy fixture returned values that differed from parts of its historical expected mapping and needs human review; successful extraction does not establish full-field accuracy or future quota availability. Details and earlier failed attempts are recorded in [VERIFICATION_LOG.md](docs/VERIFICATION_LOG.md).
- Scanned/image-only documents rely on Gemini's native image/document understanding; no local OCR engine is included and scan accuracy has not been verified live.
- Documents are supplied inline and the app limits uploads to 10 MiB. Google Files API handling for larger documents is not implemented.
- Gemini model names and availability can change; confirm the selected model is available to your API project. The default model is configurable through the private root `.env`.
- The UI has no authentication or multi-user authorization.
- No payment-system integration is included.
- There is no scheduled document-retention deletion job.
- Live AI invoice extraction depends on the Google Gemini API quota.
  When the available quota is exhausted, new extraction requests may fail.
  Previously processed invoice records and the review workflow may still
  be accessible.

## How I checked it works
Backend tests:

```
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

Latest result: `51 passed, 8 deprecation warnings`. These automated tests mock Gemini and do not make real provider requests.

Current verification results are recorded in [VERIFICATION_LOG.md](docs/VERIFICATION_LOG.md).

Frontend:

```
cd frontend
npm.cmd run build
```
The backend tests include mocked Gemini success/failure paths, retry, persisted failure, and document-preserving behavior. They make no live Gemini calls. Real provider checks are separate: the text-only and minimal PDF requests and all five structured fixture extractions succeeded with Gemini 3.5 Flash Lite in isolated temporary storage after the backend was restarted with the updated model configuration. Earlier Gemini 4 Hydrogen failures, including the stale-process quota failure, are retained in the verification log.

The fixture verification script requires a configured personal Gemini key and sends five real fixture documents to the API, which can consume quota. Without a key, it stops before uploading any fixture. The fixtures are in [backend/test_invoices](backend/test_invoices).

The dashboard and invoice detail view were also checked manually. Persisted browser verification records are invoices 27, 28, 30, 31 and 32; these are distinct from the isolated fixture run and are documented in the verification log. The log also records the later correction to invoice ID 32's duplicate rationale.

Repeated uploads of test fixtures created additional invoice records. These were retained as part of the testing history.

## How I used AI tools
Copilot was used to generate and refactor application code, tests and documentation. I specified the challenge, reviewed generated output, found and corrected bugs through test failures, and selected the architecture and assumptions. AI code was not treated as correct until it passed code review and test execution.

The human-maintained AI usage and decision summary is in [AI_USAGE_TRANSCRIPT.md](docs/AI_USAGE_TRANSCRIPT.md); it is a disclosure summary, not a verbatim conversation transcript.
The collected Copilot conversation record is in [COPILOT_TRANSCRIPT.md](docs/COPILOT_TRANSCRIPT.md); it is not guaranteed complete or verbatim.

Real Gemini checks and automated mocked tests are reported separately in [VERIFICATION_LOG.md](docs/VERIFICATION_LOG.md). The latest isolated Gemini 3.5 Flash Lite fixture run extracted all five synthetic fixtures successfully; earlier timed-out or quota-limited attempts are historical and are not represented as successful requests. Automated tests use mocked SDK responses only.

## What I'd do next with more time

- Recheck live extraction when the Gemini model or provider configuration changes, and evaluate accuracy on additional representative invoices.
- Add council-approved invoice formats, currencies and language support.
- Improve extraction layout and source-page evidence.
- Add purchase-order matching when a council policy and system data are available.
- Add production authentication and role-based access.
- Add deployment, database backup and document-retention controls.
- Add browser/UI tests and signed PDF/image test evidence.


## Demo

- Live Application: https://the-invoice-that-almost-got-paid.vercel.app/
- Backend API: https://the-invoice-that-almost-got-paid.onrender.com/docs
- Demo Video: https://youtu.be/tgWUSOXdQkw