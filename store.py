"""Single-tenant store. All duplicate and transition checks run inside a write transaction."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from extract import identity, issues


@contextmanager
def db(write=False):
    directory = Path(os.environ.get("DATA_DIR", "data"))
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(directory / "desk.sqlite", timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


def init():
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS docs(
          id TEXT PRIMARY KEY, digest TEXT UNIQUE NOT NULL, identity TEXT, status TEXT NOT NULL,
          fields TEXT NOT NULL, original TEXT NOT NULL, alerts TEXT NOT NULL,
          lines TEXT NOT NULL, page_count INTEGER NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE UNIQUE INDEX IF NOT EXISTS business ON docs(identity) WHERE status!='rejected';
        CREATE TABLE IF NOT EXISTS pages(doc TEXT, page INTEGER, png TEXT, PRIMARY KEY(doc,page));
        CREATE TABLE IF NOT EXISTS history(doc TEXT, action TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
        """)


def receipt(row):
    return dict(id=row["id"], status=row["status"], replayed=True)


def lookup(c, digest):
    row = c.execute("SELECT id,status FROM docs WHERE digest=?", (digest,)).fetchone()
    if row:
        return receipt(row)


def save(digest, fields, alerts, lines, previews):
    ref, key = uuid4().hex, identity(fields)
    status = "review" if alerts else "ready"
    with db(True) as c:
        previous = lookup(c, digest)
        if previous:
            return previous
        existing = c.execute(
            "SELECT id,status FROM docs WHERE identity=? AND status!='rejected'", (key,)
        ).fetchone()
        if existing:
            # Different bytes may be a revised invoice, even if OCR looks identical.
            raise HTTPException(409, "Reference already in queue. Compare with " + existing["id"])
        snapshot = json.dumps(fields)
        c.execute(
            "INSERT INTO docs VALUES (?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)",
            (
                ref,
                digest,
                key,
                status,
                snapshot,
                snapshot,
                json.dumps(alerts),
                json.dumps(lines),
                len(previews),
            ),
        )
        c.executemany(
            "INSERT INTO pages VALUES (?,?,?)", [(ref, i, p) for i, p in enumerate(previews)]
        )
        c.execute("INSERT INTO history(doc,action) VALUES (?,?)", (ref, "received"))
    return dict(id=ref, status=status, replayed=False)


def record(c, ref):
    row = c.execute("SELECT * FROM docs WHERE id=?", (ref,)).fetchone()
    if not row:
        raise HTTPException(404, "Document not found")
    result = dict(row)
    for k in ["fields", "original", "alerts", "lines"]:
        result[k] = json.loads(result[k])
    result["history"] = [
        dict(x)
        for x in c.execute("SELECT action,at FROM history WHERE doc=? ORDER BY rowid", (ref,))
    ]
    return result


def decide(ref, action, fields):
    with db(True) as c:
        item = record(c, ref)
        if item["status"] not in ("review", "ready"):
            raise HTTPException(409, "Already decided")
        if action == "approved":
            errors = issues(fields)
            if errors:
                raise HTTPException(422, " / ".join(errors))
            try:
                c.execute(
                    "UPDATE docs SET identity=?, fields=? WHERE id=?",
                    (identity(fields), json.dumps(fields), ref),
                )
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Duplicate after correction") from None
        c.execute("UPDATE docs SET status=? WHERE id=?", (action, ref))
        c.execute("INSERT INTO history(doc,action) VALUES (?,?)", (ref, action))
        return record(c, ref)
