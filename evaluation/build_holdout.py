"""Generate the frozen test partition separately. No dependency on the extractor."""

import hashlib
import json
from pathlib import Path

import pypdfium2 as pdfium
from reportlab.pdfgen.canvas import Canvas

DEST = Path(__file__).parent / "heldout"
# kind, issuer, number, date, currency, subtotal, tax, total
CASES = [
    ("invoice", "Alpine Foundry", "AL-3728", "2026-03-12", "USD", "315.00", "31.50", "346.50"),
    ("receipt", "Summit Retail", "SM-8825", "2026-05-27", "EUR", "87.40", "8.74", "96.14"),
    ("invoice", "Meridian Print", "MP-5634", "2026-07-10", "GBP", "240.00", "48.00", "288.00"),
    ("invoice", "Amber Freight", "AF-9462", "2026-08-18", "CAD", "680.00", "34.00", "714.00"),
    ("receipt", "Pine Mart", "PM-4329", "2026-01-22", "USD", "15.90", "1.59", "17.49"),
    ("invoice", "Beacon Glass", "BG-6205", "2026-09-25", "EUR", "99.50", "19.90", "119.40"),
    ("receipt", "River Station", "RS-3576", "2026-06-14", "GBP", "30.00", "6.00", "36.00"),
    ("invoice", "Quartz Mills", "QM-2796", "2026-02-17", "USD", "4200.00", "0.00", "4200.00"),
    ("invoice", "Juniper Labs", "JL-2538", "2026-10-09", "EUR", "178.25", "35.65", "213.90"),
    ("receipt", "Bay Coffee", "BC-8425", "2026-11-07", "CAD", "20.00", "2.60", "22.60"),
    ("invoice", "Clear Paper", "CP-7623", "2026-04-13", "GBP", "140.00", "14.00", "154.00"),
    ("invoice", "Hazel Parts", "HP-4827", "2026-12-16", "USD", "965.30", "96.53", "1061.83"),
]
FIELDS = "kind issuer number date currency subtotal tax total".split()


def build():
    DEST.mkdir(exist_ok=True)
    manifest = {}
    for i, case in enumerate(CASES):
        kind, vendor, num, date, cur, net, tax, gross = case
        template = i % 3
        file = DEST / f"case-{i + 1:02}.pdf"
        width = [510, 338, 545][template]
        c = Canvas(str(file), pagesize=(width, 502), invariant=True)
        c.setFillColorRGB(0.09, 0.14, 0.22)
        c.setFont(["Times-Bold", "Courier-Bold", "Helvetica-Bold"][template], 24)
        c.drawString(23, 453, kind.upper())
        c.setStrokeColorRGB(0.1, 0.42, 0.52)
        c.line(22, 435, width - 22, 435)
        pairs = [
            [
                ("Supplier", vendor),
                ("Document No", num),
                ("Issued", date),
                ("Currency", cur),
                ("Net amount", net),
                ("VAT", tax),
                ("Amount due", gross),
            ],
            [
                ("Ref", num),
                ("Merchant", vendor),
                ("Date", date),
                ("Currency", cur),
                ("Subtotal", net),
                ("Tax", tax),
                ("Total", gross),
            ],
            [
                ("Date", date),
                ("From", vendor),
                ("Reference", num),
                ("Currency", cur),
                ("Net", net),
                ("Sales tax", tax),
                ("Grand total", gross),
            ],
        ][template]
        for j, (key, value) in enumerate(pairs):
            y = 395 - 47 * j
            c.setFont(["Times-Roman", "Courier", "Helvetica"][template], [18, 14, 16][template])
            if template == 1:
                c.drawString(23, y, key + ": " + value)
            else:
                c.drawString(25, y, key)
                c.drawRightString(width - 25, y, value)
        c.line(22, 88, width - 22, 88)
        c.setFont("Helvetica", 10)
        c.drawString(23, 46, "SYNTHETIC    /    TEST ONLY")
        c.save()
        fmt = ["pdf", "jpg", "png", "jpg", "pdf", "png", "png", "jpg", "pdf", "png", "jpg", "pdf"][
            i
        ]
        if fmt != "pdf":
            pdf = pdfium.PdfDocument(file)
            page = pdf[0]
            bmp = page.render(scale=1.15 if i in (7, 10) else 2.4)
            bmp.to_pil().save(file.with_suffix("." + fmt), quality=45 if i == 10 else 87)
            bmp.close()
            page.close()
            pdf.close()
            file.unlink()
            file = file.with_suffix("." + fmt)
        manifest[file.name] = dict(
            layout=template,
            fields=dict(zip(FIELDS, case)),
            sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
        )
    (DEST.parent / "truth.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    build()
