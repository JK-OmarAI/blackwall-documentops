# API and integrations

Use JSON and `X-Ops-Key` on the local API. Decisions and audit preparation also require `X-Approval-Key`. The public shell only serves the UI, static assets and `GET /health`. Send credentials in headers, never in URLs.

| Method and route | Contract |
|---|---|
| POST /events | `{"content_b64":"<base64 without data URI>" }`. Returns `id`, `status`, `replayed`. |
| GET /documents | Queue summary. |
| GET /documents/{id} | Fields, OCR evidence, alerts, history and page count. |
| GET /documents/{id}/pages/0 | Authenticated PNG raster. Page numbers start at zero. |
| POST /documents/{id}/decision | `{"action":"approved","fields":{...}}` using all eight strings from the detail response, or `{"action":"rejected"}`. Final decisions cannot be overwritten. |
| GET /export/{format} | `xlsx`, `csv` or `json` for all approved records. Empty selection returns 409. |
| POST /documents/{id}/audit-payload | [Enrichment schema by example](../examples/enrichment.json) for an approved invoice. Returns an object locally. No outbound call. |

Example using Python 3.11 from the repository root. Set `OPS_KEY` in the environment for the API, or `WEBHOOK_KEY` for n8n. For n8n, set `VIA_N8N=1` too.

```python
import base64, json, os, pathlib, urllib.request

via = os.getenv("VIA_N8N") == "1"
address = "127.0.0.1:8181/webhook/documentops-v1" if via else "127.0.0.1:8180/events"
header, env = ("X-Webhook-Key", "WEBHOOK_KEY") if via else ("X-Ops-Key", "OPS_KEY")
raw = pathlib.Path("examples/compute.pdf").read_bytes()
body = json.dumps({"content_b64": base64.b64encode(raw).decode()}).encode()
req = urllib.request.Request(
    "http://" + address, body, headers={header: os.environ[env], "Content-Type": "application/json"}
)
print(json.load(urllib.request.urlopen(req, timeout=90)))
```

## n8n

1. Start `docker compose --profile automation up -d --build --wait`. Open [local n8n](http://localhost:8181) and set up its local owner. The HTTP cookie configuration is for loopback only.
2. Import [intake.json](../n8n/intake.json). Create two **Header Auth** credentials. Assign an independent random `X-Webhook-Key` to **Authenticated intake** and `X-Ops-Key` with the API operator key to **Process event**. Keep reviewer access out of n8n.
3. Confirm the Compose endpoint `http://api:8000/events` and publish this workflow only inside the sandbox. The HTTP node passes the body and returns the API status. Successful, failed and manual execution saving is disabled. Do not pin uploaded data.
4. Submit the Python example twice. The second response reuses the ID. Unpublish the test workflow after use. Network errors allow three node attempts. HTTP errors are passed through to the caller.

On 401/403 check credentials. On 413, 415 or 422 check file limits, type and fields. Compare originals manually on 409. For 429, 503 or a lost response, retry the identical file after 5, 10 and 20 seconds at most, then inspect the queue. A retry can repeat OCR before another transaction commits. Unique records and single final decisions are enforced at commit.

## Smart Invoice Audit

Use the paired review version of [Smart Invoice Audit](https://github.com/JK-OmarAI/smart-invoice-audit-pipeline) with POST `/api/audit/documentops`. Earlier builds lack the issuer check. Upgrade the mock first. This demo uses HTTP directly and does not need n8n or Docker.

### Repeat the isolated trial

Install the DocumentOps test requirements including the local OCR prerequisites in the README and use Node 22.13+ (tested on 24). From this repository run the following with a trusted, reviewed Smart Invoice Audit checkout. This launches code from that directory.

```sh
python scripts/audit_demo.py --audit-root ../smart-invoice-audit-pipeline
```

The script binds both processes to loopback on ephemeral ports, creates fresh keys, uses a temporary review database and in-memory mock ledger, and closes its own services. It compares eight fields against a fixed synthetic truth before exercising a **scripted reviewer**. It checks pre-approval blocks, operator denial, an identical upload, three exports, a supplier mismatch, a successful PO match, replay and a changed due date. No key needs to be set. See the [browser recording](audit-demo.mp4). Its last two screens are an evidence view of the actual HTTP receipts and ledger count, separate from the product UI.

### Interactive review

1. Use only a trusted local DocumentOps at 8180 and the paired mock. In separate shells configure each service with its own keys. Set `OPS_KEY`, `APPROVAL_KEY` and `ERP_API_KEY` together only in the adapter shell. Keep reviewer credentials out of n8n.
2. Upload [auditable.pdf](../examples/auditable.pdf), check the issuer, totals and all other fields, and approve. Copy the ID from the intake receipt. Extracted data can now be exported. Export means a reviewer accepted the extraction. Accounting may still flag or reject the invoice.
3. Independently verify vendor, tax ID, PO, due date, lines and bank details. [enrichment.json](../examples/enrichment.json) belongs only to this synthetic Acme fixture. `compute.pdf` is a different vendor. Run once.

```sh
python scripts/send_audit.py DOCUMENT_ID examples/enrichment.json --send --erp-port 3002
```

Only the reviewed issuer and invoice fields come from the desk. It does not persist enrichment. Line amounts must reconcile in cents. The adapter checks the returned invoice, total, currency, duplicate flag, arithmetic and decision consistency. The mock checks the issuer against its own vendor name after case and space normalization. This is a consistency check, not proof of legal identity or a signed approval. The mock trusts authenticated callers and older routes retain their original scope. Restrict all endpoints to the synthetic lab.

A 201 creates a decision, which may still require manual audit. A 200 reuses one. Investigate 409 conflicts and 422 mismatches against the original. For missing or malformed replies, reconcile the ledger before retrying. No fallback route, redirects or automatic retries. Rolling back either checkout requires pausing the adapter. Keep existing records and do not pair the old unchecked adapter with live data.
