"""BLACKWALL DocumentOps. Bind to loopback behind the local workbench."""

import base64
import binascii
import hashlib
import json
import os
import secrets
import sqlite3
import subprocess as sp
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field

import store
from extract import FIELDS, extract
from output import Enrichment, Strict, audit_payload, export

BASE = Path(__file__).resolve().parent
MAX_FILE = 5 * 1024**2
SLOTS = threading.BoundedSemaphore(2)


@asynccontextmanager
async def lifespan(app):
    keys = [os.getenv(name, "") for name in ("OPS_KEY", "APPROVAL_KEY")]
    if any(len(k) < 32 or not k.isascii() or not k.isalnum() for k in keys) or keys[0] == keys[1]:
        raise RuntimeError("Configure two distinct random alphanumeric keys (32+ characters)")
    store.init()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(RequestValidationError)
async def bad_body(request, exc):
    return JSONResponse({"detail": "Invalid request fields"}, 422)


@app.exception_handler(sqlite3.Error)
async def db_error(request, exc):
    return JSONResponse({"detail": "Storage unavailable"}, 503)


def authorized(r, header, name):
    val = r.headers.get(header, "")
    return val.isascii() and secrets.compare_digest(val, os.environ[name])


@app.middleware("http")
async def guard(r: Request, call_next):
    path = r.url.path
    public = r.method == "GET" and (path in ("/", "/health") or path.startswith("/web/"))
    response = None
    if not public and not authorized(r, "X-Ops-Key", "OPS_KEY"):
        response = JSONResponse({"detail": "Operator key required"}, 401)
    elif r.method == "POST":
        limit = 7 * 1024**2 if path == "/events" else 65536
        if r.headers.get("content-type", "").split(";")[0].lower() != "application/json":
            response = JSONResponse({"detail": "Send application/json"}, 415)
        else:
            body = bytearray()
            async for chunk in r.stream():
                if len(body) + len(chunk) > limit:
                    response = JSONResponse({"detail": "Body too large"}, 413)
                    break
                body.extend(chunk)
            if response is None:
                r._body = bytes(body)
    if response is None:
        response = await call_next(r)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
        }
    )
    return response


def reviewer(request):
    if not authorized(request, "X-Approval-Key", "APPROVAL_KEY"):
        raise HTTPException(403, "Reviewer key required")


@app.get("/health")
def health():
    with store.db() as c:
        c.execute("SELECT id FROM docs LIMIT 1")
    return {"status": "ok"}


@app.get("/")
def home():
    return FileResponse(BASE / "web/index.html")


app.mount("/web", StaticFiles(directory=BASE / "web"))


def run_worker(raw):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "PATH",
            "TEMP",
            "TMP",
            "HOME",
            "WINDIR",
            "LANG",
            "SYSTEMDRIVE",
            "USERPROFILE",
        }
    }
    env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="2")
    try:
        result = sp.run(
            [sys.executable, "-I", "-B", str(BASE / "worker.py")],
            input=raw,
            capture_output=True,
            check=False,
            timeout=60,
            env=env,
            creationflags=getattr(sp, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, sp.TimeoutExpired):
        raise HTTPException(503, "OCR unavailable or timed out") from None
    if result.returncode == 2:
        raise HTTPException(422, "Unreadable, encrypted or oversized document")
    if result.returncode:
        raise HTTPException(503, "OCR process failed")
    try:
        return json.loads(result.stdout)
    except ValueError:
        raise HTTPException(503, "Invalid OCR response") from None


class Upload(Strict):
    content_b64: str


@app.post("/events")
def intake(body: Upload):
    try:
        raw = base64.b64decode(body.content_b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "Invalid base64") from None
    if len(raw) > MAX_FILE:
        raise HTTPException(413, "Limit is 5 MiB")
    if not raw.startswith((b"%PDF-", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        raise HTTPException(415, "Expected PDF, PNG or JPEG")
    digest = hashlib.sha256(raw).hexdigest()
    with store.db() as c:
        hit = store.lookup(c, digest)
        if hit:
            return hit
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, "OCR busy. Retry shortly", headers={"Retry-After": "5"})
    try:
        out = run_worker(raw)
        fields, alerts = extract(out["lines"])
        return store.save(digest, fields, alerts, out["lines"], out["previews"])
    finally:
        SLOTS.release()


@app.get("/documents")
def listing():
    with store.db() as c:
        return [
            dict(id=row["id"], fields=json.loads(row["fields"]), status=row["status"])
            for row in c.execute("SELECT id,fields,status FROM docs ORDER BY rowid DESC")
        ]


@app.get("/documents/{ref}")
def get_document(ref: str):
    with store.db() as c:
        return store.record(c, ref)


@app.get("/documents/{ref}/pages/{page}")
def preview(ref: str, page: int):
    with store.db() as c:
        row = c.execute("SELECT png FROM pages WHERE doc=? AND page=?", (ref, page)).fetchone()
    if not row:
        raise HTTPException(404, "Page not found")
    return Response(base64.b64decode(row[0]), media_type="image/png")


class Decision(Strict):
    action: Literal["approved", "rejected"]
    fields: dict[str, str] = Field(default_factory=dict)


@app.post("/documents/{ref}/decision")
def decision(ref: str, body: Decision, request: Request):
    reviewer(request)
    if body.action == "approved" and set(body.fields) != set(FIELDS):
        raise HTTPException(422, "Provide all eight fields")
    return store.decide(ref, body.action, body.fields)


@app.post("/documents/{ref}/audit-payload")
def build(ref: str, body: Enrichment, request: Request):
    reviewer(request)
    return audit_payload(get_document(ref), body)


@app.get("/export/{fmt}")
def download(fmt: str):
    return export(fmt)
