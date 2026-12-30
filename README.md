# BLACKWALL DocumentOps

[العربية](README.ar.md) · [Screen recording](docs/demo.mp4) · [API and automation](docs/integration.md) · [Test evidence](docs/verification.md) · [CI](https://github.com/JK-OmarAI/blackwall-documentops/actions)

A local review desk for English invoices and receipts. Compare the scanned page to eight suggested fields, inspect discrepancies and export only records a reviewer approved. A payment team can pass approved invoices to [Smart Invoice Audit](https://github.com/JK-OmarAI/smart-invoice-audit-pipeline) for its existing purchase-order and anomaly checks.

**Synthetic demonstration.** Single organization, local operator and separate reviewer key. No paid model API or cloud OCR. No customer records or production deployment.

<picture>
  <source media="(max-width: 950px)" srcset="docs/mobile.png">
  <img src="docs/review.png" alt="Actual review desk showing a ten-dollar discrepancy">
</picture>

## Run locally

Use Docker Compose v2 and Python 3.11. From a fresh checkout, run once to generate two independent keys, then start the app.

```sh
python scripts/setup.py
docker compose up -d --build --wait api
```

Open [the desk](http://127.0.0.1:8180). Use `OPS_KEY` from the new private `.env` to unlock. Share `APPROVAL_KEY` only with the reviewer. Setup refuses to replace an existing key file. Restrict filesystem access and keep the file out of source control. The first build downloads public packages and bundled OCR models.

1. Upload [the mismatched freight invoice](examples/freight.png). Compare 1,700.00 plus 150.00 with the printed total of 1,860.00. Reject it with the reviewer key. Never alter a source discrepancy just to make the numbers balance.
2. Upload [the valid invoice](examples/compute.pdf) or [the receipt](examples/counter.jpg). Check every field against the image. Correct only verified transcription errors. Approve and export XLSX, CSV or JSON. Re-upload identical bytes to reopen the same record.
3. Open the recognition and history panels to compare confidence, original predictions and decisions. Click Lock when done. [Approved view](docs/approved.png) · [Mobile layout](docs/mobile.png).
4. Stop with `docker compose --profile automation down`. Keep the volume. Start with `docker compose up -d --wait api` to resume.

For a host-only run with Python 3.11, create and activate a virtual environment. Install `python -m pip install --only-binary=:all: -r requirements-test.txt`. Set the two randomly generated alphanumeric values as environment variables in the running shell. The host process does not load `.env` automatically. Run `python -m uvicorn main:app --host 127.0.0.1 --port 8180 --no-access-log --ws none`. Linux needs the libraries listed in [Dockerfile](Dockerfile).

## What the checks mean

| Stage | Behavior |
|---|---|
| Intake | PDF up to three pages, single PNG or JPEG, 5 MiB per file, 12 MP per input image. One logical document per upload. |
| Extraction | CPU OCR on every page, including PDFs. English labels and Latin text. Kind, issuer, reference, ISO date, currency, subtotal, tax, total. |
| Review | Missing, ambiguous or low-confidence text and arithmetic errors are flagged. Even a clean read requires a decision. Amounts use two decimal places and USD, EUR, GBP or CAD. |
| Duplicates | File hash checked before OCR and again under a write lock. Active normalized issuer, kind and reference must be unique, including after edits. Different bytes under one key return 409. |
| Handoff | Approved records only. CSV viewers may auto-convert IDs. Use XLSX or JSON to preserve text identifiers. Smart Invoice Audit receives supplementary details only on explicit local submission. |

On a frozen synthetic set, **95 of 96 fields** and **11 of 12 documents** matched exactly before review. One JPEG produced an empty total and entered review. [Predictions and method](docs/verification.md) describe the small sample, normalization and limitations. This does not estimate performance on a customer's scans.

## Workflow

<picture>
  <source media="(max-width: 950px)" srcset="docs/visual-architecture/workflow-mobile.png">
  <img src="docs/visual-architecture/workflow-dark.png" alt="Dark node-based workflow">
</picture>

[Editable diagram](docs/visual-architecture/diagram.json) · [SVG](docs/visual-architecture/workflow-dark.svg) · [Source trace](docs/visual-architecture/SOURCES.md) · [System architecture](docs/visual-architecture/architecture.png) · [Portfolio card](docs/visual-architecture/linkedin.png)

### System architecture

<picture>
  <source media="(max-width: 950px)" srcset="docs/visual-architecture/architecture-mobile.png">
  <img src="docs/visual-architecture/architecture.png" alt="System architecture">
</picture>

[Approval and mobile views](docs/gallery.md)

## Verify

In the activated test environment at repository root, run

```sh
python -m pip check
ruff check .
ruff format --check .
node --check web/app.js
python -m pytest -q
python -m evaluation.score
```

[Security and recovery](docs/verification.md) cover local data storage and limitations. See [the workflow](n8n/intake.json) and [setup guide](docs/integration.md) for n8n. Keep the service on loopback and use synthetic files only.

Built by JK · BLACKWALL Standards v1.1.0. The two web fonts have their OFL notices in [web/fonts](web/fonts). Review third-party package, OCR model and n8n licensing before redistribution or hosted use.

## Verified invoice handoff

[Watch the local demo](docs/audit-demo.mp4) · [Run the two-service trial](docs/integration.md#smart-invoice-audit) · [Evidence](docs/verification.md#paired-review-trial)

Use `examples/auditable.pdf` with the matching supplier on the paired mock. Approval unlocks reviewed exports. Sending to the auditor is separate and explicit. The synthetic USD 1,850 invoice created one record across two submissions. An issuer mismatch was refused. The reviewer action in the video is scripted.

<picture>
  <source media="(max-width: 950px)" srcset="docs/visual-architecture/handoff-mobile.png">
  <img src="docs/visual-architecture/handoff.png" alt="Two independent outcomes after reviewer approval">
</picture>

[Editable workflow](docs/visual-architecture/handoff.svg) · [Code references](docs/visual-architecture/SOURCES.md)
