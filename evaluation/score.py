"""Exact strings, including empty predictions and all files in the manifest."""

import hashlib
import json
from pathlib import Path

from extract import FIELDS, extract
from worker import pages, recognize

HERE = Path(__file__).resolve().parent


def score():
    cases = json.loads((HERE / "truth.json").read_bytes())
    assert len(cases) == 12
    hits = dict.fromkeys(FIELDS, 0)
    errors = {}
    flagged = 0
    for file, row in cases.items():
        raw = (HERE / "heldout" / file).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == row["sha256"]
        found, alerts = extract(recognize(list(pages(raw)))["lines"])
        flagged += bool(alerts)
        for key in FIELDS:
            if found[key] == row["fields"][key]:
                hits[key] += 1
            else:
                errors.setdefault(file, {})[key] = found[key]
    return dict(
        files=len(cases),
        correct_fields=sum(hits.values()),
        possible=len(cases) * len(hits),
        exact_documents=len(cases) - len(errors),
        flagged=flagged,
        by_field=hits,
        incorrect_predictions=errors,
        parser_sha256=hashlib.sha256((HERE.parent / "extract.py").read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    print(json.dumps(score(), indent=2))
