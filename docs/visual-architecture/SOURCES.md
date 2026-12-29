# Visual Architecture V1

[diagram.json](diagram.json) is the source for the canonical dark [workflow](workflow-dark.svg), [architecture](architecture.svg) and [portfolio card](linkedin.svg). Numbered source IDs resolve at repository root. SVG text remains editable. The workflow PNG is 3200 × 2400.

| Node | Observable path |
|---|---|
| Intake | [Webhook](../../n8n/intake.json) or [browser](../../web/app.js) → [guard and intake](../../main.py) → [lookup](../../store.py). The request receives an ID or an explicit error. |
| Worker | [run_worker](../../main.py) limits simultaneous calls and the deadline. [pages and recognize](../../worker.py) rasterize, recognize and order lines. Invalid input returns 422. Worker timeout returns 503. |
| Validate | [extract, issues and identity](../../extract.py) → [save](../../store.py). Digest replay and business conflicts are checked under a write transaction. |
| Decision | [decision](../../main.py) verifies reviewer access. [decide](../../store.py) validates corrected fields and saves one final state. Rejected and pending records are excluded by [export](../../output.py). |
| Optional audit | [audit_payload](../../output.py) prepares invoices only. The [manual adapter](../../scripts/send_audit.py) sends to the existing local auditor only on explicit request. |
