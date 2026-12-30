"""Exercise two trusted local checkouts with ephemeral keys and synthetic records only."""

import argparse
import base64
import csv
import http.client
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import send_audit
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
ROUTE = "/api/audit/documentops"


def request(port, path, headers, body=None, expected=200, binary=False):
    conn = http.client.HTTPConnection(HOST, port, timeout=60)
    try:
        if body is None:
            conn.request("GET", path, headers=headers)
        else:
            conn.request(
                "POST", path, json.dumps(body), {"Content-Type": "application/json", **headers}
            )
        response = conn.getresponse()
        if response.status != expected:
            raise RuntimeError(f"{path} expected {expected}, got {response.status}")
        return response.read() if binary else json.load(response)
    finally:
        conn.close()


@contextmanager
def server(directory, command, settings, variable):
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {"PATH", "SYSTEMROOT", "TMP", "TEMP", "USERPROFILE", "HOME", "WINDIR", "LANG"}
    }
    env.update(settings)
    env[variable] = str(port)
    proc = subprocess.Popen(
        command,
        cwd=directory,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        for _ in range(60):
            if proc.poll() is not None:
                raise RuntimeError(f"{variable} service exited during startup")
            try:
                request(port, "/health", {})
                break
            except OSError:
                time.sleep(0.25)
        else:
            raise TimeoutError(variable)
        yield port
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(10)


@contextmanager
def services(audit_root):
    keys = {name: secrets.token_hex(32) for name in ("OPS_KEY", "APPROVAL_KEY", "ERP_API_KEY")}
    with tempfile.TemporaryDirectory() as data:
        desk = dict(DATA_DIR=data, OPS_KEY=keys["OPS_KEY"], APPROVAL_KEY=keys["APPROVAL_KEY"])
        ledger = dict(HOST=HOST, ERP_API_KEY=keys["ERP_API_KEY"], ERP_DB_PATH=":memory:")
        with (
            server(
                ROOT,
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "uvicorn",
                    "main:app",
                    "--host",
                    HOST,
                    "--no-access-log",
                ],
                desk,
                "UVICORN_PORT",
            ) as api,
            server(audit_root, ["node", "mock-erp/server.js"], ledger, "ERP_PORT") as erp,
            patch.dict(os.environ, keys),
        ):
            yield api, erp


def verify(api, erp):
    operator = {"X-Ops-Key": os.environ["OPS_KEY"]}
    reviewer = {**operator, "X-Approval-Key": os.environ["APPROVAL_KEY"]}
    auditor = {"X-ERP-API-Key": os.environ["ERP_API_KEY"]}
    examples = ROOT / "examples"
    event = {"content_b64": base64.b64encode((examples / "auditable.pdf").read_bytes()).decode()}
    extra = json.loads((examples / "enrichment.json").read_bytes())
    first = request(api, "/events", operator, event)
    second = request(api, "/events", operator, event)
    ref = first["id"]
    assert not first["replayed"] and second["replayed"] and second["id"] == ref
    path = "/documents/" + ref
    fields = request(api, path, operator)["fields"]
    assert fields == dict(
        kind="invoice",
        issuer="Acme Cloud Infrastructure Inc",
        number="INV-2026-002",
        date="2026-11-15",
        currency="USD",
        subtotal="1700.00",
        tax="150.00",
        total="1850.00",
    ), fields
    decision = dict(action="approved", fields=fields)
    request(api, "/export/json", operator, expected=409)
    request(api, path + "/audit-payload", reviewer, extra, 409)
    request(api, path + "/decision", operator, decision, 403)
    request(api, path + "/decision", reviewer, decision)
    assert request(api, "/export/json", operator) == [fields]
    csv_data = request(api, "/export/csv", operator, binary=True)
    assert list(csv.DictReader(io.StringIO(csv_data.decode("utf-8-sig")))) == [fields]
    book = load_workbook(io.BytesIO(request(api, "/export/xlsx", operator, binary=True)))
    sheet = book.active
    assert sheet.max_row == 2 and sheet["H2"].value == 1850
    payload = request(api, path + "/audit-payload", reviewer, extra)
    request(erp, ROUTE, auditor, dict(payload, issuer="Orbit Systems"), 422)
    assert request(erp, "/api/invoices", auditor)["count"] == 0
    receipts = []
    for expected in (201, 200):
        status, receipt = send_audit.send(ref, extra, api, erp)
        assert (
            status == expected and receipt["decision"] == "AUTO_APPROVED" and receipt["po_matched"]
        )
        receipts.append(status)
    request(erp, ROUTE, auditor, dict(payload, due_date="2027-01-01"), 409)
    count = request(erp, "/api/invoices", auditor)["count"]
    assert count == 1 and len(request(api, "/documents", operator)) == 1
    print(
        json.dumps(
            dict(
                synthetic=True,
                review="scripted",
                exports=["JSON", "CSV", "XLSX"],
                statuses=receipts,
                invoice_count=count,
                decision=receipt["decision"],
                usd=sheet["H2"].value,
                wrong_issuer=422,
                changed_due_date=409,
            )
        )
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit-root", type=Path, required=True)
    args = parser.parse_args()
    with services(args.audit_root.resolve(strict=True)) as ports:
        verify(*ports)
