"""Model configuration and preservation utilities for BioMind."""

from biomind.models.config import (
    DNA_EMBEDDING_DIM,
    TEXT_EMBEDDING_DIM,
    ModelRegistry,
    ModelSpec,
    get_model_registry,
    resolve_device,
    resolve_dtype,
    verify_dnabert2_mps_snapshot,
)

__all__ = [
    "DNA_EMBEDDING_DIM",
    "TEXT_EMBEDDING_DIM",
    "ModelRegistry",
    "ModelSpec",
    "get_model_registry",
    "resolve_device",
    "resolve_dtype",
    "verify_dnabert2_mps_snapshot",
]
