"""English labelled forms. Never turn a prediction into approval."""

import re
from datetime import date
from decimal import Decimal

LABELS = {
    "issuer": r"vendor|supplier|merchant|issuer|from",
    "number": r"(?:invoice|receipt|document)\s*(?:number|no\.?|#)|reference|ref\.?",
    "date": r"(?:invoice\s*)?date|issued(?:\s*on)?",
    "currency": r"currency|ccy",
    "subtotal": r"sub\s*total|net(?:\s*amount)?",
    "tax": r"sales\s*tax|tax(?:\s*amount)?|vat",
    "total": r"grand\s*total|amount\s*due|total(?:\s*amount)?",
}
FIELDS = ["kind", *LABELS]
MONEY = ("subtotal", "tax", "total")
IDENT = r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}"
AMOUNT = r"(?:0|[1-9][0-9]{0,6})\.[0-9]{2}"
RULES = dict(
    kind=r"invoice|receipt",
    issuer=r"[A-Za-z0-9][A-Za-z0-9 &.,'()-]{0,99}",
    number=IDENT,
    date=r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
    currency="USD|EUR|GBP|CAD",
    **dict.fromkeys(MONEY, AMOUNT),
)


def issues(fields):
    errors = []
    for key, pattern in RULES.items():
        value = fields.get(key, "")
        if not re.fullmatch(pattern, value) or value != value.strip():
            errors.append("Check " + key)
        elif key == "date":
            try:
                date.fromisoformat(value)
            except ValueError:
                errors.append("Invalid calendar date")
    if all(re.fullmatch(AMOUNT, fields.get(k, "")) for k in MONEY):
        net, tax, total = [Decimal(fields[k]) for k in MONEY]
        if net + tax != total:
            errors.append(f"Total mismatch. Expected {net + tax:.2f}")
    return errors


def identity(fields):
    if all(re.fullmatch(RULES[k], fields[k]) for k in ("kind", "issuer", "number")):
        return "|".join(
            re.sub(r"[^a-z0-9]", "", fields[k].lower()) for k in ("kind", "issuer", "number")
        )


def normalize(key, value):
    if key == "issuer":
        # OCR can fuse adjacent title-case words. Display only a suggestion.
        return re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", " ", value)
    if key in ("currency", "number"):
        return value.upper()
    if key in MONEY and re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+\.[0-9]{2}", value):
        return value.replace(",", "")
    return value


def extract(lines):
    fields = dict.fromkeys(FIELDS, "")
    alerts = set()
    for line, score in lines:
        line = line.strip()
        if score < 0.90:
            alerts.add("Low recognition confidence")
        if line.lower() in ("invoice", "receipt"):
            key, value = "kind", line.lower()
        else:
            for key, pattern in LABELS.items():
                match = re.fullmatch(rf"(?:{pattern})\s*(?:[:#]\s*)?(.+)", line, re.I)
                if match:
                    value = normalize(key, match[1].strip())
                    break
            else:
                continue
        if fields[key] and fields[key] != value:
            alerts.add("Conflicting " + key)
        else:
            fields[key] = value
    return fields, issues(fields) + sorted(alerts)
