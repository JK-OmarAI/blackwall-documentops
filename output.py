"""Export reviewed data and build the existing Smart Invoice Audit contract locally."""

import csv
import io
import json
from decimal import Decimal

from fastapi import HTTPException, Response
from openpyxl import Workbook
from pydantic import BaseModel, ConfigDict, Field

from extract import FIELDS, IDENT, MONEY, issues
from store import db


def export(fmt):
    if fmt not in ("csv", "xlsx", "json"):
        raise HTTPException(404, "Unknown export")
    with db() as c:
        data = [
            json.loads(row[0])
            for row in c.execute("SELECT fields FROM docs WHERE status='approved' ORDER BY rowid")
        ]
    if not data:
        raise HTTPException(409, "No approvals yet")
    if any(issues(row) for row in data):
        raise HTTPException(409, "Invalid stored document")
    if fmt == "json":
        content, mime = json.dumps(data).encode(), "application/json"
    elif fmt == "csv":
        buf = io.StringIO(newline="")
        writer = csv.DictWriter(buf, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(data)
        content, mime = buf.getvalue().encode("utf-8-sig"), "text/csv"
    else:
        book = Workbook()
        sheet = book.active
        sheet.title = "Approved"
        sheet.freeze_panes = "A2"
        sheet.append(FIELDS)
        for row in data:
            sheet.append([Decimal(row[k]) if k in MONEY else row[k] for k in FIELDS])
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = max(
                14, max(len(str(c.value)) + 2 for c in col)
            )
            if col[0].value in MONEY:
                for cell in col[1:]:
                    cell.number_format = "0.00"
        binary = io.BytesIO()
        book.save(binary)
        content = binary.getvalue()
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        content,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="approved.{fmt}"'},
    )


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Line(Strict):
    description: str = Field(min_length=1, max_length=200, pattern=r"^[ -~]+$")
    sku: str = Field(pattern="^" + IDENT + "$")
    quantity: int = Field(gt=0, le=1000000)
    unit_price: float = Field(ge=0, le=10000000)


class Bank(Strict):
    account_number: str = Field(pattern="^" + IDENT + "$")
    routing_number: str = Field(pattern="^" + IDENT + "$")


class Enrichment(Strict):
    bank_details: Bank
    vendor_tax_id: str = Field(pattern="^" + IDENT + "$")
    vendor_id: str = Field(pattern="^" + IDENT + "$")
    po_number: str = Field(pattern="^" + IDENT + "$")
    due_date: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    line_items: list[Line] = Field(min_length=1, max_length=100)


def audit_payload(item, extra):
    from datetime import date

    f = item["fields"]
    if item["status"] != "approved" or f["kind"] != "invoice":
        raise HTTPException(409, "Approve an invoice first")
    try:
        if date.fromisoformat(extra.due_date) < date.fromisoformat(f["date"]):
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Invalid due date") from None
    if issues(f) or Decimal(f["total"]) <= 0:
        raise HTTPException(409, "Verify the stored invoice")
    subtotal = Decimal(0)
    for line in extra.line_items:
        price = Decimal(str(line.unit_price))
        if price != price.quantize(Decimal("0.01")) or not line.description.strip():
            raise HTTPException(422, "Verify the supplemental line")
        subtotal += price * line.quantity
    if subtotal != Decimal(f["subtotal"]):
        raise HTTPException(422, "Supplemental lines do not match the approved subtotal")
    return dict(
        **extra.model_dump(),
        issuer=f["issuer"],
        invoice_number=f["number"],
        invoice_date=f["date"],
        currency=f["currency"],
        subtotal=float(f["subtotal"]),
        tax_amount=float(f["tax"]),
        total_amount=float(f["total"]),
    )
