# Verification and operating limits

## Measurement

The generator [build_holdout.py](../evaluation/build_holdout.py) produced a separate, frozen set before parser development. [truth.json](../evaluation/truth.json) binds every input to SHA-256. Run `python -m evaluation.score` at repository root to verify those hashes and run real CPU recognition against the checked-in files. Do not regenerate the set to measure a release. [Development examples](../examples) use separate vendors, IDs, labels and a different document generator. No runtime lookup of expected fields.

| Before human edits | Exact matches |
|---|---|
| Kind, issuer, reference, date, currency, subtotal, tax | 12/12 **each** |
| Total | 11/12 |
| All fields | 95/96 (98.96%) |
| Entire document | 11/12 (91.67%) |

The first local run and a formatting regression run agreed. [Recorded output](../evaluation/results.json) includes the current parser hash. The prediction for the [second receipt](../evaluation/heldout/case-02.jpg) had an empty total instead of 96.14, flagged for review. The metric compares extracted strings exactly with truth, including blanks. It measures the complete OCR and label parser, including uppercase codes, removing valid thousands separators and splitting fused title-case names. Those heuristics can also misread real brands. A confidence score is a model signal, never a guarantee.

Twelve synthetic documents across three layouts, four PDF, four PNG and four JPEG files, in English. The same author designed the fixtures and extractor for this supported schema. This is a disjoint functional holdout, not an independent blind study. It is too small to estimate customer performance, fraud detection or general document coverage. No handwriting, skew correction, general table extraction, Arabic OCR or multiple invoices in a single file. Set aside a new independent corpus before tuning. CI regression floors are 90 fields and 9 full matches on this set. These are engineering alarms, not service commitments.

## Evidence and repeatability

- [Tests](../tests) cover all three formats, multi-page blanks, bad input, payload limits, authentication, errors, duplicate races, a competing final decision, corrected identity collision, export round trips, audit preparation, workflow configuration and SQLite backup restoration. Baseline Python 3.11 run with `python -m pytest -q` passed 24 cases. Starlette emitted one deprecation warning about the test HTTP client.
- Isolated n8n 2.45.7 imported and executed the workflow with temporary credentials and loopback networking. A wrong key returned 403. A valid PDF returned 200 twice with a common ID, replay false then true.
- Historical transport test only. The example issuer and supplier did not match. An isolated copy of Smart Invoice Audit at `16234e4cb69fa5901ce72d85dbc4075362fce580` used its real HTTP endpoint and an in-memory demo database. The approved synthetic compute invoice plus sample enrichment returned 201, then 200 with a duplicate indication. No production ERP was involved.
- [Browser recording](demo.mp4) shows rejection, PDF upload, inspection, approval and export. The downloaded workbook contained one approved record for 1850.00. Desktop and mobile captures use synthetic records. [CI](../.github/workflows/ci.yml) builds the non-root container and tests PDF intake and replay on a fresh disposable volume.

## Operational boundaries

- A single-process FastAPI desk and local SQLite WAL avoid an external queue for modest workloads. Two workers may recognize documents concurrently. A 60-second process timeout, 5 MiB raw file limit, 7 MiB JSON ceiling, pixel and page limits bound common workloads. The worker receives a restricted environment. It is a subprocess, not a hardened sandbox. Compose limits memory and processes. Do not accept arbitrary public uploads.
- Document pages are rasterized, resized and stored with recognized text, original suggestions, digest and decisions. Binary originals are not archived. Keep originals separately under controlled access. No application-level encryption, expiry or multi-user identity. Protect the data volume and downloads. Shared keys cannot establish individual attribution. Plan separate identities, retention, encrypted backups, rate limits, isolated parsing and capacity monitoring before handling sensitive records.
- Identical file bytes always reopen the same record, including rejections. A different file with a matching normalized active reference receives 409. OCR errors can hide matches, and punctuation normalization can cause false conflicts. Review possible collisions manually. A reviewer can correct bad OCR, not authorize invalid arithmetic. Records with missing identifiers cannot be approved. Incorrect final decisions require controlled reconciliation outside this demo.
- CSV and spreadsheet fields are restricted to validated patterns and safe leading characters. Ignore suspicious input and compare all extracted fields visually. Only accept verified supplemental bank data in the separate local audit step.
- The image parser accepts PNG/JPEG only. 16-bit grayscale PNGs (`I;16`) are linearly scaled to 8-bit grayscale with exact 16-bit `tRNS` alpha masking (and out-of-range signed 32-bit `I` inputs fail closed with HTTP 422). Previously ingested blank 16-bit records created before this fix are not repaired retroactively because binary originals are not archived and `docs.digest` enforces replay; if an affected original exists externally, reconcile it by rejecting the blank record and re-ingesting a controlled re-encoded revision while preserving the prior audit history. Pillow 13.0.0 has advisory GHSA-rr9w-vmjp-9cg9 concerning ImageMath integer division and modulo. This pipeline neither uses those operations nor accepts TIFF. Track upstream fixes. Package metadata checks do not cover every system library, native codec or supply-chain risk.
- For rollback, stop writes, keep the named volume, and snapshot it offline including SQLite sidecars. Restore a consistent snapshot into an isolated volume with the matching Git revision. Verify health, record counts and replay before resuming. Reconcile intervening transactions before any switch. Never restore over new work. The recovery test exercises SQLite backup and reopen, not a production cutover.

## Paired review trial

On Windows, DocumentOps tests moved from 24 to 32 passing cases with the same TestClient deprecation warning. Smart Invoice Audit passed seven offline suites before and after. The previous adapter accepted the wrong supplier pairing. The new reviewed route rejected it with HTTP 422 and no entry. Seven invalid response variants now stop the adapter. Run [the isolated test](integration.md#repeat-the-isolated-trial) to repeat the following checks.

| Check | Observed |
|---|---|
| Duplicate PDF | One document ID |
| Export or handoff before approval | 409 |
| Operator alone attempts approval | 403 |
| Scripted approval and exports | JSON and CSV matched eight fields, Excel contained one row with USD 1,850 |
| Approved invoice plus checked enrichment | 201, valid math, PO match, AUTO_APPROVED |
| Exact replay then changed due date | 200 then 409, one ledger record |

[Recording](audit-demo.mp4) uses Chrome and the local HTTP services. No funds or external notifications. This tests one synthetic happy path and selected failures, without a production ERP or fresh real n8n deployment.
