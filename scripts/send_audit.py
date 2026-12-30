"""Manual loopback handoff. Requires an approved invoice and verified enrichment."""

import argparse
import http.client
import json
import os
import re
from pathlib import Path


def post(port, path, body, headers):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request(
            "POST", path, json.dumps(body), {"Content-Type": "application/json", **headers}
        )
        response = conn.getresponse()
        if response.status not in (200, 201):
            raise SystemExit(f"Local request failed ({response.status}). No redirect or retry.")
        return response.status, json.load(response)
    finally:
        conn.close()


def send(ref, extra, api_port=8180, erp_port=3002):
    if not re.fullmatch("[a-f0-9]{32}", ref):
        raise ValueError("Invalid ID")
    _, payload = post(
        api_port,
        "/documents/" + ref + "/audit-payload",
        extra,
        {"X-Ops-Key": os.environ["OPS_KEY"], "X-Approval-Key": os.environ["APPROVAL_KEY"]},
    )
    status, receipt = post(
        erp_port, "/api/audit/documentops", payload, {"X-ERP-API-Key": os.environ["ERP_API_KEY"]}
    )
    if (
        not isinstance(receipt, dict)
        or receipt.get("invoice_number") != payload["invoice_number"].upper()
        or receipt.get("is_duplicate") is not (status == 200)
        or receipt.get("currency") != payload["currency"]
        or receipt.get("total_amount") != payload["total_amount"]
        or receipt.get("math_valid") is not True
        or type(receipt.get("po_matched")) is not bool
        or receipt.get("decision")
        not in ("AUTO_APPROVED", "REJECTED_FRAUD_ALERT", "MANUAL_AUDIT_REQUIRED")
        or (receipt["decision"] == "AUTO_APPROVED" and not receipt["po_matched"])
    ):
        raise SystemExit("Unverified audit receipt. Reconcile before retrying.")
    return status, receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("id")
    parser.add_argument("enrichment", type=Path)
    parser.add_argument("--send", action="store_true", required=True)
    parser.add_argument("--erp-port", type=int, default=3002)
    args = parser.parse_args()
    status, result = send(args.id, json.loads(args.enrichment.read_bytes()), erp_port=args.erp_port)
    print(status, result.get("decision", "No decision"))
