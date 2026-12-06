# Report exports — implementation validation, 1 December 2026

Implemented PDF and Markdown exports of stored commercial analyses, available
from brand Overview, Knowledge base and Market. Users choose a summary, full
detail or specific sections, and one audience or all available audiences.
Exports do not require a campaign, do not launch missing research and do not
reserve model credits or a model-job allowance.

The immutable `brandreport` snapshot retains selected findings, source quotes,
qualifications, capture dates and input version references. Repeated identical
exports reuse history; later analyses do not alter earlier reports. Concurrent
analysis refreshes during construction are refused rather than mixing version
references and findings. Unavailable or stale dossier sections are withheld.

## Verification actually performed

- Backend full scripted suite: **2,375 passed**, two existing deprecation warnings.
  After the final font-coverage adjustment, the targeted report suite passed
  **18 tests**, including embedded star glyph coverage, source-text preservation,
  account/brand isolation, zero model calls, zero quota changes, snapshot reuse,
  version changes, size bounds, S3 miss/outage fallback and the private S3 SDK contract.
- Ruff `app tests`: clean.
- Frontend tests: **40 passed**; lint, TypeScript and static production build passed.
- Generated API schema checked against OpenAPI.
- Disposable SQLite migration upgrade, rollback/re-upgrade and metadata parity passed.
  New head: `a16f03d9c251`, following `9cc72045ff9a`.
- SAM template validation with lint and egress CloudFormation lint passed.
- A disposable installation using the API hash lock passed dependency checks and
  API/provider construction with prepaid mode both off and on; no provider request.
- Distribution wheel inspected: both bundled DejaVu fonts and their license included.

## Real browser and PDF inspection

Used the real local UI and backend against a disposable copy of the captured
Sunsama audit database. Downloaded summary PDF, full PDF and a custom Markdown
containing only selected-audience research. Reopened the dialog and confirmed
saved reports. An empty brand correctly disabled downloads. No page errors;
390-pixel viewport had no horizontal overflow. Only report-creation POSTs were
made during the export flow; no campaign or research was launched.

Final samples, downloaded from the authenticated report API:

- [Summary PDF](../../output/pdf/sunsama-summary.pdf): 6 pages, 58,171 bytes,
  17 source links, about 0.422 seconds for the local API download/regeneration.
- [Full PDF](../../output/pdf/sunsama-full.pdf): 17 pages, 92,795 bytes,
  73 source links, about 0.234 seconds locally.
- [Audience-only Markdown](../../output/pdf/sunsama-audience-only.md).

All final pages were rasterized with Poppler and visually inspected. A missing
star glyph found with the original font was fixed using bundled DejaVu fonts;
the actual Capterra source quote was inspected again with its stars visible.
These timings are local observations, not AWS cold-start guarantees.

## AWS and billing boundary

SAM provisions an encrypted, private, TLS-only S3 cache with 90-day object
expiration and scoped API permissions. The egress template adds an S3 Gateway
Endpoint. A cache outage falls back to bounded deterministic rendering from the
stored snapshot. Downloads pass through the authenticated API.

No deployment or real payment was performed. No subscription/API model quota
was spent for this implementation validation. The existing refusal to enable
prepaid charging on distributed model jobs remains unchanged: integrating that
metering and recurring Stripe subscriptions is a separate billing task. Exports
are explicitly included rather than sold or charged again per download.
