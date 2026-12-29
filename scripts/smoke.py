"""Run against a disposable Compose volume only."""

import base64
import json
from pathlib import Path
from urllib.request import Request, urlopen

key = dict(line.split("=", 1) for line in Path(".env").read_text().splitlines())["OPS_KEY"]
data = base64.b64encode(Path("examples/compute.pdf").read_bytes()).decode()
for replay in (False, True):
    req = Request(
        "http://127.0.0.1:8180/events",
        json.dumps(dict(content_b64=data)).encode(),
        headers={"X-Ops-Key": key, "Content-Type": "application/json"},
    )
    with urlopen(req, timeout=75) as response:
        receipt = json.load(response)
        assert receipt["status"] == "ready" and receipt["replayed"] is replay
        if not replay:
            original = receipt["id"]
        else:
            assert original == receipt["id"]
print("PASS container PDF OCR and replay")
