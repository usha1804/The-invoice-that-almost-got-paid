# AI Usage Record

This is a human-maintained summary of AI assistance and verification. It is not a verbatim conversation transcript. No prompts, responses, dates, or session references have been reconstructed or invented.

## AI tools used

- **GitHub Copilot in VS Code:** Assisted with project implementation, debugging, test design, and documentation.
- **Gemini API:** Used by SmartDocs at runtime to extract invoice fields from submitted documents. Gemini extraction output is separate from the application's validation and duplicate matching logic.

## Areas of AI assistance

- Project implementation and debugging across the application.
- Gemini invoice extraction and investigation of provider behavior.
- Test design and verification of application behavior.
- Investigation and correction of the duplicate-detection issue where invalid dates could count as matching signals.
- Documentation and README preparation.

## Human decisions and oversight

- AI extraction results require human verification; an extraction result is not an approval.
- SmartDocs does not automatically approve invoices or authorize payment.
- Invalid, missing, blank, or malformed invoice dates must not count as duplicate matching signals.
- API keys must remain private and must not be included in source code or documentation.

Invoice-field extraction is performed by the Gemini API. Validation warnings and duplicate candidates are produced by developer-written application logic, not by treating Gemini's output as a validation or duplicate decision. The application requires human review of extracted values and warnings.

## Verification record

- **Gemini 3.5 Flash Lite isolated fixture verification:** The documented isolated run successfully extracted all five synthetic fixtures using temporary database and upload storage. Successful provider responses do not establish that every field is accurate; the messy fixture had missing/invalid-field warnings and requires human review.
- **Browser verification:** Persisted browser records 27, 28, 30, 31, and 32 were checked. These are distinct from the isolated fixture run.
- **Automated backend tests:** `51 passed, 8 deprecation warnings`. These tests use mocked Gemini responses and do not make real provider requests.

Detailed fixture values, browser observations, provider history, and test evidence are recorded in [VERIFICATION_LOG.md](VERIFICATION_LOG.md).

## Transcript availability

A collected conversation record is available in [COPILOT_TRANSCRIPT.md](COPILOT_TRANSCRIPT.md). It may be curated and is not a guaranteed complete or verbatim official export. A verbatim AI conversation export is not available in the submitted project files. This document is a summary only; it must not be represented as satisfying a hiring-team requirement for actual conversation transcripts.
