# Questions and Assumptions

## Questions asked of the council

No council responses were received for this development challenge. I did not invent customer answers.

## Questions still unanswered

1. Which invoice formats must be supported beyond PDF, JPG, JPEG and PNG?
2. How frequently are scanned or image-only documents received?
3. Which languages and currencies are used?
4. What is the council's duplicate-invoice policy?
5. Is purchase-order matching required?
6. What rounding tolerance is acceptable?
7. What are the document retention and privacy requirements?
8. Which payment system is used?

## Assumptions made

| Topic | Assumption | Reason and limitation |
|---|---|---|
| File formats | PDF, JPG, JPEG and PNG | These are explicitly listed in the challenge. Other formats are rejected. |
| Upload limit | 10 MB | A conservative local MVP limit; the council did not specify a value. |
| Extraction | Gemini is the only extraction engine. Without a key or on provider/response failure the original upload is preserved and marked failed for retry | Prevents deterministic extraction from silently substituting values or masking provider failures. |
| Request timeout | 120 seconds by default, configurable from 10 to 300 seconds; one retry for transient failures | Bounds provider wait time and retry cost. Timeout should be reviewed against actual latency and deployment requirements. |
| Gemini model | `gemini-4-hydrogen` by default, configurable with `GEMINI_MODEL` | The model name was checked against Google model documentation, but availability to a reviewer's API project is not verified. |
| External processing | Gemini-enabled uploads are sent to Google's Gemini API | Confirm that council privacy, data-retention and procurement policies permit this before using real invoices. No council approval has been established. |
| Original extraction | The initial extracted values are retained separately from editable corrections | Enables a reviewer to compare corrections with what the extraction first returned. |
| Rounding | 0.01 | A practical currency-cent tolerance; not council policy. |
| Duplicate exact | All four key fields match | Exact candidate only; clerk confirmation is still required. |
| Duplicate possible | Three key fields match | Similarity is never silently confirmed as exact. |
| Extraction languages | No language-specific extraction rules; Gemini interprets the source document | Accuracy across languages is not live-verified. |
| Dates | Preserve the date text returned from the source; validation flags values that are not valid ISO dates | Unusual date formats may require human correction. |
| Storage | Local SQLite and local uploaded files | Appropriate for the 4–6 hour MVP, not a production security architecture. |
| Deployment | Local workstation or local network | No hosting credentials or council infrastructure were provided. |
| Payment | No payment integration | Explicitly prohibited by the challenge. |

