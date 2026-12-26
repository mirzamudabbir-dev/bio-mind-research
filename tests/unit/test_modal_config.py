"""Unit tests verifying Modal deployment config safety (no Redis/Celery, scale-to-zero)."""

from __future__ import annotations

import ast
from pathlib import Path

from biomind.models.config import (
    DNA_MODEL_REVISION,
    EMBED_MODEL_REVISION,
    LLM_MODEL_REVISION,
    RERANK_MODEL_REVISION,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MODAL_APP_PATH = REPO_ROOT / "deploy" / "modal_app.py"


def test_modal_app_parses_and_pins_same_revisions() -> None:
    source = MODAL_APP_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert tree is not None

    assert DNA_MODEL_REVISION in source
    assert LLM_MODEL_REVISION in source
    assert EMBED_MODEL_REVISION in source
    assert RERANK_MODEL_REVISION in source


def test_modal_app_enforces_scale_to_zero_and_no_redis_or_celery() -> None:
    source = MODAL_APP_PATH.read_text(encoding="utf-8")
    assert "min_containers=0" in source
    assert "min_containers=1" not in source
    assert "keep_warm=" not in source

    for line in source.splitlines():
        lower = line.strip().lower()
        if lower.startswith("#") or "no redis" in lower or "no celery" in lower:
            continue
        assert "redis" not in lower, f"Unexpected redis reference: {line}"
        assert "celery" not in lower, f"Unexpected celery reference: {line}"
