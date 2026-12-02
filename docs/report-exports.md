# Commercial report exports

Brands can export their stored research without generating an email or running
the whole acquisition workflow. **Export report** is available on Overview,
Knowledge base and Market. English reports support PDF and Markdown, a summary
or full detail, one audience or all available audiences, and a custom section
selection. Unavailable sections explain what is missing; exporting never starts
the missing work. The original Market Markdown endpoint remains available.

## Content and snapshots

The report builder selects existing findings, preserving their source quotes,
conditions, dates and distinctions between documented statements, user-supplied
information and inferences. It includes product knowledge, offer, evidence,
audience map, current audience research, current relevance arguments and
competitor profiles. A stale dossier is not exported as a current recommendation.
These are research findings, not measured purchases or marketing performance.

PDF and Markdown are two renderings of one typed snapshot. A `brandreport` row
stores that snapshot and the input version references. Its fingerprint includes
the brand, selected options, findings, input versions and report template version.
An identical export reuses its history entry and original date. New findings
create a new entry. Older reports retain their original content.

Exports never construct a ModelSession, reserve a model job, consume analysis
credits or increment monthly run counters. Research refreshes remain separate
operations. This change does not activate Stripe or remove the existing refusal
to use prepaid metering with distributed model jobs.

## HTTP API

All routes are scoped by the authenticated brand owner. A report id belonging
to another brand is also refused, even for an owner of both brands.

- `GET /api/brands/{id}/reports/options?audience=...`: available sections and audiences.
- `POST /api/brands/{id}/reports`: create/reuse an immutable snapshot. JSON keys:
  `detail` (`summary` or `full`), optional `audience`, optional `sections`.
  Omitted sections select all available sections. Explicit sections must be
  nonempty, unique and available for the selected audience.
- `GET /api/brands/{id}/reports?limit=25&offset=0`: dated history (maximum page size 100).
- `GET /api/brands/{id}/reports/{report_id}/download?format=pdf|md`: authenticated attachment.

Downloads remain on the authenticated API rather than issuing public links.
They use `private, no-store` and `nosniff`. The browser's shared API client
renews expired authentication for binary downloads and reports server failures
as errors instead of saving error JSON as a document.

## Runtime and AWS

ReportLab is locked in the development, Lambda and persistent-worker dependency
sets. It uses bundled DejaVu TrueType fonts (with their license) and no browser binary or remote image
fetching. Rendering has a 240,000-character snapshot limit and a 60-page ceiling;
larger selections return a readable 422 asking for fewer sections or a summary.
On the captured Sunsama data, summary and full rendering together took less than
one second locally. This is a local observation, not an AWS cold-start SLA.

The bounded deterministic render runs directly in the existing API Lambda. No
SQS queue, new model role, Step Functions flow or recurring compute is needed.
Only snapshot JSON is required for durability; generated files are a cache.

`backend/template.yaml` creates a dedicated private S3 bucket, AES256 encryption,
TLS-only access, limited API-role permissions and a 90-day cache-file lifecycle.
SAM sets `REPORT_BUCKET` on the API function. `iac/egress.yaml` adds an S3 Gateway
Endpoint to the private route table, avoiding NAT processing for this traffic.
Apply the updated egress template when rolling out the cache to an existing VPC.

S3 objects are keyed by brand, report id and fingerprint. A missing, expired or
unavailable cache falls back to rendering the same snapshot. Cache calls have
short deadlines and no automatic retries. Locally, an empty `REPORT_BUCKET`
uses direct rendering without AWS credentials or local file-storage setup.

Before deploying, run the usual backup/migration procedure through
`a16f03d9c251`, then deploy the backend and static frontend together. Never stamp
an old development database at the new head. This task does not deploy changes.

## Validation

Targeted API coverage includes selected-section isolation, selected-audience
isolation, account boundaries, immutable history, repeat-export reuse, stable
PDF regeneration, unavailable inputs, literal stored HTML, zero model calls and
zero run-quota changes, plus the private S3 SDK request contract and outage
fallback. Frontend coverage exercises binary download authentication refresh
and error handling. PDF pages and actual browser downloads are also inspected.
