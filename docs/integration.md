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

Use an isolated instance of [the existing project](https://github.com/JK-OmarAI/smart-invoice-audit-pipeline/tree/16234e4cb69fa5901ce72d85dbc4075362fce580). The optional adapter targets loopback only. After approving `compute.pdf`, use its ID from the intake receipt or queue. Set `OPS_KEY`, `APPROVAL_KEY` and the sandbox `ERP_API_KEY` in the shell, then run

```sh
python scripts/send_audit.py DOCUMENT_ID examples/enrichment.json --send --erp-port 3002
```

The adapter builds the payload locally and posts to `/api/audit` using `X-ERP-API-Key`. No automatic retries, redirects or external host. Only status and decision are printed. Supply verified vendor, PO, due date, lines and bank data independently. The fixture is purely synthetic and fits only the sample. DocumentOps neither infers bank data nor writes enrichment to SQLite. The separate auditor owns line reconciliation, anomaly and PO decisions, including any configured side effects. Never use a live ERP for this demo.
