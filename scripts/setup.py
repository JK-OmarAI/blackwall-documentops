"""Write fresh local keys once. Never print their values."""

import os
import secrets
from pathlib import Path

path = Path(__file__).resolve().parents[1] / ".env"
with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as output:
    for name in ("OPS_KEY", "APPROVAL_KEY"):
        print(name + "=" + secrets.token_hex(32), file=output)
print("Created .env. Restrict it to the local operator. Keep both values private.")
