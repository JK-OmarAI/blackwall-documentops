import json
import secrets
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

import main
import store


def test_restore_and_replay(tmp_path, monkeypatch):
    key = secrets.token_hex(32)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "primary"))
    monkeypatch.setenv("OPS_KEY", key)
    monkeypatch.setenv("APPROVAL_KEY", secrets.token_hex(32))
    with TestClient(main.app) as client:
        record = store.save("hash", dict.fromkeys(main.FIELDS, ""), ["Check"], [], [])
        assert client.get("/health").status_code == 200
        with store.db() as c, sqlite3.connect(tmp_path / "desk.sqlite") as target:
            c.backup(target)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    with TestClient(main.app, headers={"X-Ops-Key": key}) as client:
        assert client.get("/documents").json()[0]["id"] == record["id"]
        with store.db() as db:
            assert store.lookup(db, "hash")["replayed"]


def test_automation_boundary():
    wf = json.loads(Path("n8n/intake.json").read_bytes())
    hook, api, reply = wf["nodes"]
    assert hook["parameters"]["authentication"] == "headerAuth"
    assert api["parameters"]["url"] == "http://api:8000/events"
    assert api["parameters"]["genericAuthType"] == "httpHeaderAuth"
    assert not any("credentials" in n for n in wf["nodes"])
    assert not wf["active"] and not wf["settings"]["saveManualExecutions"]
    assert reply["parameters"]["options"]["responseCode"] == "={{ $json.statusCode }}"


def test_human_correction_preserves_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    store.init()
    f = dict(
        kind="receipt",
        issuer="Example",
        number="TX-10",
        date="2026-06-10",
        currency="USD",
        subtotal="12.00",
        tax="0.60",
        total="",
    )
    ref = store.save("hash", f, ["Check total"], [], [])["id"]
    fixed = store.decide(ref, "approved", dict(f, total="12.60"))
    assert fixed["original"] == f and fixed["fields"]["total"] == "12.60"
    assert fixed["alerts"] == ["Check total"]
