"""Synthetic development fixtures only."""

from pathlib import Path

import pypdfium2 as pdfium
from reportlab.pdfgen.canvas import Canvas

base = Path(__file__).resolve().parents[1] / "examples"
for stub, issuer, ref, cost, kind in [
    ("auditable", "Acme Cloud Infrastructure Inc", "INV-2026-002", "1850.00", "Invoice"),
    ("compute", "Orbit Systems", "INV-2026-001", "1850.00", "Invoice"),
    ("freight", "Northline Cargo", "NC-8752", "1860.00", "Invoice"),
    ("counter", "Paper Mill", "PM-1287", "1850.00", "Receipt"),
]:
    file = base / (stub + ".pdf")
    c = Canvas(str(file), pagesize=(480, 570), invariant=True)
    c.setTitle("Synthetic example")
    c.setFillColorRGB(0.08, 0.14, 0.21)
    c.setFont("Helvetica-Bold", 32)
    c.drawString(34, 504, kind.upper())
    c.setFillColorRGB(0.72, 0.12, 0.18)
    c.rect(35, 479, 410, 3, fill=1, stroke=0)
    for i, (k, v) in enumerate(
        [
            ("Vendor" if kind == "Invoice" else "Merchant", issuer),
            ("Reference", ref),
            ("Date", "2026-11-15"),
            ("Currency", "USD"),
            ("Subtotal", "1700.00"),
            ("Tax", "150.00"),
            ("Total", cost),
        ]
    ):
        y = 432 - i * 46 - (25 if i >= 4 else 0)
        if i == 6:
            c.setFillColorRGB(0.9, 0.93, 0.96)
            c.rect(28, y - 16, 424, 47, fill=1, stroke=0)
        c.setFillColorRGB(0.17, 0.23, 0.29)
        c.setFont("Helvetica-Bold" if i == 6 else "Helvetica", 17)
        c.drawString(36, y, k)
        c.drawRightString(440, y, v)
    c.setFont("Helvetica", 11)
    c.drawString(36, 46, "SYNTHETIC DOCUMENT   /   NOT FOR PAYMENT")
    c.save()
    if stub not in {"compute", "auditable"}:
        pdf = pdfium.PdfDocument(file)
        page = pdf[0]
        bitmap = page.render(scale=2.5)
        bitmap.to_pil().save(file.with_suffix(".jpg" if stub == "counter" else ".png"), quality=92)
        bitmap.close()
        page.close()
        pdf.close()
        file.unlink()
