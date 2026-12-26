"""Unit tests for BioMind model configuration and snapshot preservation."""

from pathlib import Path

import pytest

from biomind.models.config import (
    DNA_EMBEDDING_DIM,
    DNA_MODEL_ID,
    DNA_MODEL_REVISION,
    EMBED_MODEL_ID,
    EMBED_MODEL_REVISION,
    LLM_MODEL_ID,
    LLM_MODEL_REVISION,
    RERANK_MODEL_ID,
    RERANK_MODEL_REVISION,
    TEXT_EMBEDDING_DIM,
    get_model_registry,
    is_low_ram_mode,
    resolve_device,
    verify_dnabert2_mps_snapshot,
)


def test_embedding_spaces_are_distinct() -> None:
    """DNABERT-2 (768) and BGE-small (384) must remain separate dimensions."""
    assert DNA_EMBEDDING_DIM == 768
    assert TEXT_EMBEDDING_DIM == 384
    assert DNA_EMBEDDING_DIM != TEXT_EMBEDDING_DIM


def test_default_model_registry_matches_tested_baseline() -> None:
    """Preserve exact model IDs, pinned revisions, precisions, and dimensions."""
    registry = get_model_registry(env={"BIOMIND_DEVICE": "cpu"})

    assert registry.device == "cpu"

    assert registry.dna.model_id == DNA_MODEL_ID == "zhihan1996/DNABERT-2-117M"
    assert registry.dna.revision == DNA_MODEL_REVISION
    assert registry.dna.dtype_name == "float32"
    assert registry.dna.output_dim == 768

    assert registry.llm.model_id == LLM_MODEL_ID == "Qwen/Qwen3-0.6B"
    assert registry.llm.revision == LLM_MODEL_REVISION
    assert registry.llm.dtype_name == "float16"

    assert registry.embeddings.model_id == EMBED_MODEL_ID == "BAAI/bge-small-en-v1.5"
    assert registry.embeddings.revision == EMBED_MODEL_REVISION
    assert registry.embeddings.output_dim == 384

    assert registry.reranker.model_id == RERANK_MODEL_ID == "BAAI/bge-reranker-base"
    assert registry.reranker.revision == RERANK_MODEL_REVISION
    assert registry.reranker.dtype_name == "float16"


def test_device_resolution_validation() -> None:
    """Device resolver accepts explicit targets and rejects invalid names."""
    assert resolve_device("cpu") == "cpu"
    assert resolve_device("mps") == "mps"
    assert resolve_device("cuda") == "cuda"
    assert resolve_device("auto") in {"mps", "cuda", "cpu"}

    with pytest.raises(ValueError, match="Unsupported device"):
        resolve_device("tpu")


def test_invalid_dtype_override_raises() -> None:
    """Invalid dtype environment overrides fail deterministically."""
    with pytest.raises(ValueError, match="Unsupported dtype"):
        get_model_registry(env={"BIOMIND_DEVICE": "cpu", "BIOMIND_LLM_DTYPE": "int3"})


def test_local_dnabert2_snapshot_integrity() -> None:
    """Local patched DNABERT-2 snapshot must exist with Triton fallback and pinned revision."""
    snapshot_dir = Path("models/dnabert2-mps")
    if not snapshot_dir.is_dir():
        pytest.skip("Local models/dnabert2-mps snapshot is gitignored and absent in CI.")
    result = verify_dnabert2_mps_snapshot(snapshot_dir)

    assert result["triton_fallback_patched"] is True
    assert result["recorded_revision"] == DNA_MODEL_REVISION
    assert result["revision_matches"] is True


def test_verify_dnabert2_missing_dir_raises(tmp_path: Path) -> None:
    """Missing snapshot directory raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        verify_dnabert2_mps_snapshot(tmp_path / "does-not-exist")


def test_is_low_ram_mode_flag() -> None:
    """Low-RAM mode defaults to False and parses truthy values cleanly."""
    assert is_low_ram_mode(env={}) is False
    assert is_low_ram_mode(env={"BIOMIND_LOW_RAM": "true"}) is True
    assert is_low_ram_mode(env={"BIOMIND_LOW_RAM": "1"}) is True
    assert is_low_ram_mode(env={"BIOMIND_LOW_RAM": "false"}) is False
