import base64
import csv
import io
import json
import secrets
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

import main
import store
import worker
from extract import extract, issues

EX = Path(__file__).resolve().parents[1] / "examples"
GOOD = dict(
    kind="invoice",
    issuer="Orbit Systems",
    number="INV-2026-001",
    date="2026-11-15",
    currency="USD",
    subtotal="1700.00",
    tax="150.00",
    total="1850.00",
)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    key, approval = secrets.token_hex(24), secrets.token_hex(24)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OPS_KEY", key)
    monkeypatch.setenv("APPROVAL_KEY", approval)
    with TestClient(main.app, headers={"X-Ops-Key": key}) as client:
        yield client, {"X-Approval-Key": approval}


def submit(c, raw):
    return c.post("/events", json={"content_b64": base64.b64encode(raw).decode()})


def seed(fields=GOOD, digest="one"):
    return store.save(digest, fields, issues(fields), [], [])["id"]


def decide(c, auth, ref, fields, action="approved"):
    return c.post(
        "/documents/" + ref + "/decision", headers=auth, json=dict(action=action, fields=fields)
    )


@pytest.mark.parametrize(
    "file,status", [("compute.pdf", "ready"), ("counter.jpg", "ready"), ("freight.png", "review")]
)
def test_real_offline_ocr(desk, file, status):
    c, auth = desk
    raw = (EX / file).read_bytes()
    item = submit(c, raw).json()
    assert item["status"] == status and not item["replayed"]
    assert submit(c, raw).json() == dict(item, replayed=True)
    ref = item["id"]
    data = c.get("/documents/" + ref).json()
    assert c.get("/documents/" + ref + "/pages/0").content.startswith(b"\x89PNG")
    assert c.get("/documents/" + ref + "/pages/1").status_code == 404
    assert c.get("/export/json").status_code == 409
    if file == "compute.pdf":
        assert data["fields"] == GOOD
    if file == "counter.jpg":
        assert data["fields"]["kind"] == "receipt"
    if status == "review":
        assert "1850.00" in str(data["alerts"])
        assert decide(c, auth, ref, data["fields"]).status_code == 422
        assert decide(c, auth, ref, {}, "rejected").status_code == 200
        assert c.get("/export/json").status_code == 409


def test_exports_and_audit(desk):
    c, auth = desk
    ref = seed()
    seed(dict(GOOD, number="other", total="0.02"), "two")
    ep = "/documents/" + ref + "/audit-payload"
    extra = json.loads((EX / "enrichment.json").read_bytes())
    assert c.post(ep, headers=auth, json=extra).status_code == 409
    assert decide(c, {}, ref, GOOD).status_code == 403
    assert decide(c, auth, ref, GOOD).status_code == 200
    assert c.post(ep, json=extra).status_code == 403
    assert c.post(ep, headers=auth, json=dict(extra, due_date="2000-01-01")).status_code == 422
    assert c.post(ep, headers=auth, json=extra).json()["total_amount"] == 1850
    assert c.get("/export/json").json() == [GOOD]
    assert list(csv.DictReader(io.StringIO(c.get("/export/csv").content.decode("utf-8-sig")))) == [
        GOOD
    ]
    book = openpyxl.load_workbook(io.BytesIO(c.get("/export/xlsx").content))
    assert book.active.max_row == 2 and book.active["H2"].value == 1850
    assert c.get("/export/pdf").status_code == 404


def test_auth_and_privacy(desk):
    c, _ = desk
    assert c.get("/health").status_code == 200
    assert "frame-ancestors 'none'" in c.get("/").headers["Content-Security-Policy"]
    for url in ("/documents", "/documents/id", "/documents/id/pages/0", "/export/json"):
        assert c.get(url, headers={"X-Ops-Key": ""}).status_code == 401
    assert c.post("/events", headers={"X-Ops-Key": "wrong"}).status_code == 401
    assert c.post("/events", content=b"{}").status_code == 415
    r = c.post("/events", json={"secret": "do-not-reflect"})
    assert r.status_code == 422 and "do-not-reflect" not in r.text
    assert c.post("/events", json={"content_b64": "^"}).status_code == 422
    assert c.get("/web/%2e%2e/store.py").status_code == 404
    assert (
        c.post(
            "/events",
            headers={"content-type": "application/json"},
            content=iter([b"a" * 1048576] * 8),
        ).status_code
        == 413
    )


def test_unsafe_input(desk):
    c, _ = desk
    assert submit(c, b"<svg/>").status_code == 415
    assert submit(c, b"X" * (main.MAX_FILE + 1)).status_code == 413
    assert submit(c, b"%PDF-corrupt").status_code == 422
    buf = io.BytesIO()
    Image.new("1", (4001, 3000)).save(buf, format="PNG")
    assert submit(c, buf.getvalue()).status_code == 422


def test_pages_blank_and_limit(desk):
    c, _ = desk
    for n in [2, 4]:
        buf = io.BytesIO()
        pdf = Canvas(buf, pagesize=(200, 200))
        for _ in range(n):
            pdf.showPage()
        pdf.save()
        result = submit(c, buf.getvalue())
        if n == 4:
            assert result.status_code == 422
        else:
            assert result.json()["status"] == "review"
            assert c.get("/documents/" + result.json()["id"]).json()["page_count"] == 2


@pytest.mark.parametrize(
    "key,val",
    [
        ("issuer", "=CMD()"),
        ("issuer", "\t-X"),
        ("number", "+42"),
        ("total", "1850.01"),
        ("date", "2026-02-29"),
        ("currency", "XXX"),
        ("subtotal", "1e3"),
        ("tax", "-0.01"),
        ("kind", "statement"),
        ("issuer", "<script>"),
    ],
)
def test_invalid_corrections(desk, key, val):
    c, auth = desk
    assert decide(c, auth, seed(), dict(GOOD, **{key: val})).status_code == 422


def test_uncertain():
    fields, warnings = extract([("Invoice", 0.99), ("Total 20.00", 0.6), ("Total 25.00", 0.98)])
    assert "Conflicting total" in warnings and "Low recognition confidence" in warnings
    assert fields["total"] == "20.00"


def test_duplicate_and_transition_race(desk, monkeypatch):
    c, auth = desk
    barrier = threading.Barrier(2)

    def fake(raw):
        barrier.wait(10)
        return dict(
            lines=[["Invoice", 1], ["Vendor Orbit Systems", 1], ["Ref INV-2026-001", 1]],
            previews=[],
        )

    monkeypatch.setattr(main, "run_worker", fake)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: submit(c, b"%PDF-1").json(), range(2)))
        assert sorted(r["replayed"] for r in results) == [False, True]
        ref = results[0]["id"]
        assert results[1]["id"] == ref and len(c.get("/documents").json()) == 1
        codes = list(pool.map(lambda _: decide(c, auth, ref, GOOD).status_code, range(2)))
    assert sorted(codes) == [200, 409]
    assert len(c.get("/documents/" + ref).json()["history"]) == 2
    with pytest.raises(main.HTTPException) as exc:
        seed(dict(GOOD, issuer="ORBITSYSTEMS", total="2100.00"), "other")
    assert exc.value.status_code == 409
    other = seed(dict(GOOD, number="NEW"), "new")
    assert decide(c, auth, other, GOOD).status_code == 409


def test_timeout_and_saturation(desk, monkeypatch):
    c, _ = desk

    def fail(*a, **kw):
        assert "OPS_KEY" not in kw["env"]
        raise subprocess.TimeoutExpired("private-value", 60)

    monkeypatch.setattr(main.sp, "run", fail)
    with main.SLOTS, main.SLOTS:
        assert submit(c, b"%PDF-1").status_code == 429
    r = submit(c, b"%PDF-1")
    assert r.status_code == 503 and "private-value" not in r.text
    assert c.get("/documents").json() == []


def test_fail_closed(monkeypatch):
    monkeypatch.setenv("APPROVAL_KEY", "x" * 40)
    monkeypatch.setenv("OPS_KEY", "x" * 40)
    with pytest.raises(RuntimeError):
        with TestClient(main.app):
            pass


def test_approved_issuer_and_erp_precision(desk):
    c, auth = desk
    ref = seed()
    decide(c, auth, ref, GOOD)
    url = "/documents/" + ref + "/audit-payload"
    extra = json.loads((EX / "enrichment.json").read_bytes())
    assert c.post(url, headers=auth, json=extra).json()["issuer"] == GOOD["issuer"]
    for bad in [120.001, 120.01]:
        extra["line_items"][0]["unit_price"] = bad
        assert c.post(url, headers=auth, json=extra).status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"invoice_number": "OTHER"},
        {"po_matched": False},
        {"is_duplicate": True},
        {"math_valid": False},
        {"currency": "EUR"},
        {"total_amount": 1851},
        {"decision": "PAID"},
    ],
)
def test_unverified_audit_receipt_stops(monkeypatch, change):
    from scripts import send_audit

    for name in ("OPS_KEY", "APPROVAL_KEY", "ERP_API_KEY"):
        monkeypatch.setenv(name, secrets.token_hex(32))
    values = dict(invoice_number="INV-TEST", currency="USD", total_amount=1850)
    receipt = dict(
        values, decision="AUTO_APPROVED", is_duplicate=False, math_valid=True, po_matched=True
    )
    replies = iter([(200, values), (201, {**receipt, **change})])
    monkeypatch.setattr(send_audit, "post", lambda *_: next(replies))
    with pytest.raises(SystemExit, match="Unverified"):
        send_audit.send("a" * 32, {})


def test_16bit_grayscale_png_preserves_tonal_range_and_exact_trns(desk):
    c, _ = desk
    img = Image.new("I;16", (120, 120), 60000)
    for y in range(20, 50):
        for x in range(20, 50):
            img.putpixel((x, y), 8000)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    raw_16bit = buf.getvalue()

    rendered = list(worker.pages(raw_16bit))
    assert len(rendered) == 1 and rendered[0].mode == "RGB"
    assert rendered[0].getpixel((5, 5))[0] >= 225 and rendered[0].getpixel((35, 35))[0] <= 40

    # EXIF Orientation 6 (90 deg CW) must preserve 16-bit ink and rotate cleanly.
    exif = Image.Exif()
    exif[274] = 6
    buf_exif = io.BytesIO()
    img.save(buf_exif, format="PNG", exif=exif)
    rotated = list(worker.pages(buf_exif.getvalue()))[0]
    assert rotated.getpixel((5, 5))[0] >= 225 and rotated.getpixel((85, 35))[0] <= 40

    # Exact 16-bit tRNS transparency must not erase adjacent 16-bit shades in the same 8-bit bucket.
    trns_img = Image.new("I;16", (100, 100), 60000)
    trns_img.putpixel((10, 10), 0)
    trns_img.putpixel((20, 20), 1)
    buf_trns = io.BytesIO()
    trns_img.save(buf_trns, format="PNG", transparency=0)
    trns_out = list(worker.pages(buf_trns.getvalue()))[0]
    assert trns_out.getpixel((10, 10)) == (255, 255, 255)
    assert trns_out.getpixel((20, 20)) == (0, 0, 0)

    # Signed 32-bit mode I outside 0..65535 must fail closed rather than silently mis-scaling.
    bad_i = Image.new("I", (40, 40), -5)
    with pytest.raises(ValueError):
        worker._scale_16bit(bad_i, None)
    high_i = Image.new("I", (40, 40), 70000)
    with pytest.raises(ValueError):
        worker._scale_16bit(high_i, None)

    # Negative checks: truncated and >12 MP oversized 16-bit PNGs must still fail closed (422).
    assert submit(c, raw_16bit[:48]).status_code == 422
    big = io.BytesIO()
    Image.new("I;16", (4001, 3000), 65535).save(big, format="PNG")
    assert submit(c, big.getvalue()).status_code == 422
