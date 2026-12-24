"""Minimal .env loader (stdlib only — no extra dependency, never logs secret values)."""

from __future__ import annotations

import os
from pathlib import Path


def load_dotenv(path: Path = Path(".env")) -> None:
    """Load key=value lines from .env into os.environ without overwriting existing vars."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        clean_key = key.strip()
        clean_val = value.strip().strip('"').strip("'")
        if clean_key and clean_val and not clean_val.startswith("PASTE_YOUR_"):
            os.environ.setdefault(clean_key, clean_val)
