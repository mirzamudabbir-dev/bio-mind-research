"""Pinned baseline configuration for BioMind's validated four-model stack.

Embedding spaces are intentionally separated:
- DNABERT-2 produces 768-dimensional DNA sequence representations.
- BGE-small-en-v1.5 produces 384-dimensional scientific text embeddings.
Never store both in the same vector column or compare them with cosine similarity.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Distinct representation dimensions (must never be mixed)
DNA_EMBEDDING_DIM = 768
TEXT_EMBEDDING_DIM = 384

# Pinned revisions captured from the validated local model cache
DNA_MODEL_ID = "zhihan1996/DNABERT-2-117M"
DNA_MODEL_REVISION = "7bce263b15377fc15361f52cfab88f8b586abda0"
DNA_MODEL_LOCAL_PATH = Path("models/dnabert2-mps")

LLM_MODEL_ID = "Qwen/Qwen3-0.6B"
LLM_MODEL_REVISION = "c1899de289a04d12100db370d81485cdf75e47ca"

EMBED_MODEL_ID = "BAAI/bge-small-en-v1.5"
EMBED_MODEL_REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"

RERANK_MODEL_ID = "BAAI/bge-reranker-base"
RERANK_MODEL_REVISION = "2cfc18c9415c912f9d8155881c133215df768a70"

# Upgraded Modal L4 (24 GB VRAM) optional models (never silently replace local baseline)
NT_MODEL_ID = "InstaDeepAI/nucleotide-transformer-v2-500m-multi-species"
NT_MODEL_REVISION = "06615c1660c892fc199840c18123f8385b3542a8"
NT_EMBEDDING_DIM = 1024  # Distinct from 768-dim DNABERT-2 and 384-dim BGE text vectors

QWEN4B_MODEL_ID = "Qwen/Qwen3-4B"
QWEN4B_MODEL_REVISION = "1cfa9a7208912126459214e8b04321603b3df60c"

ALLOWED_DEVICES = frozenset({"auto", "mps", "cuda", "cpu"})
ALLOWED_DTYPES = frozenset({"float32", "float16", "bfloat16"})


@dataclass(frozen=True)
class ModelSpec:
    """Immutable metadata for a single model in the BioMind stack."""

    role: str
    model_id: str
    revision: str
    dtype_name: str
    local_path: Path | None = None
    output_dim: int | None = None

    @property
    def load_target(self) -> str:
        """Return resolved local snapshot path when present, else Hub model ID."""
        if self.local_path is not None:
            return str(self.local_path.resolve())
        return self.model_id


@dataclass(frozen=True)
class ModelRegistry:
    """Validated four-model configuration plus target device."""

    device: str
    dna: ModelSpec
    llm: ModelSpec
    embeddings: ModelSpec
    reranker: ModelSpec


def resolve_device(preferred: str = "auto") -> str:
    """Resolve compute device without hardcoding MPS in application services."""
    normalized = preferred.strip().lower()
    if normalized not in ALLOWED_DEVICES:
        raise ValueError(
            f"Unsupported device {preferred!r}; expected one of {sorted(ALLOWED_DEVICES)}."
        )

    if normalized != "auto":
        return normalized

    try:
        import torch
    except ModuleNotFoundError:
        return "cpu"

    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def resolve_dtype(dtype_name: str) -> Any:
    """Map a validated dtype string to a torch.dtype."""
    import torch

    normalized = dtype_name.strip().lower()
    if normalized not in ALLOWED_DTYPES:
        raise ValueError(
            f"Unsupported dtype {dtype_name!r}; expected one of {sorted(ALLOWED_DTYPES)}."
        )

    return getattr(torch, normalized)


def is_low_ram_mode(env: dict[str, str] | None = None) -> bool:
    """Return True when BIOMIND_LOW_RAM asks wrappers to unload after each call."""
    source = os.environ if env is None else env
    raw = source.get("BIOMIND_LOW_RAM", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def clear_device_cache(device: str) -> None:
    """Release Python garbage and cached GPU/MPS memory after unloading a model."""
    import gc

    gc.collect()
    import torch

    if device.startswith("mps") and torch.backends.mps.is_available():
        torch.mps.synchronize()
        torch.mps.empty_cache()
    elif device.startswith("cuda") and torch.cuda.is_available():
        torch.cuda.synchronize()
        torch.cuda.empty_cache()


def get_model_registry(env: dict[str, str] | None = None) -> ModelRegistry:
    """Build the four-model registry from defaults and optional environment overrides."""
    source = os.environ if env is None else env

    device = resolve_device(source.get("BIOMIND_DEVICE", "auto"))
    dna_local_raw = source.get("BIOMIND_DNA_MODEL_PATH", str(DNA_MODEL_LOCAL_PATH))
    dna_local = Path(dna_local_raw) if dna_local_raw else None

    dna_dtype = source.get("BIOMIND_DNA_DTYPE", "float32").strip().lower()
    llm_dtype = source.get("BIOMIND_LLM_DTYPE", "float16").strip().lower()
    embed_dtype = source.get("BIOMIND_EMBED_DTYPE", "float32").strip().lower()
    rerank_dtype = source.get("BIOMIND_RERANK_DTYPE", "float16").strip().lower()

    for name in (dna_dtype, llm_dtype, embed_dtype, rerank_dtype):
        if name not in ALLOWED_DTYPES:
            raise ValueError(
                f"Unsupported dtype {name!r}; expected one of {sorted(ALLOWED_DTYPES)}."
            )

    return ModelRegistry(
        device=device,
        dna=ModelSpec(
            role="dna",
            model_id=source.get("BIOMIND_DNA_MODEL_ID", DNA_MODEL_ID),
            revision=source.get("BIOMIND_DNA_MODEL_REVISION", DNA_MODEL_REVISION),
            dtype_name=dna_dtype,
            local_path=dna_local,
            output_dim=DNA_EMBEDDING_DIM,
        ),
        llm=ModelSpec(
            role="llm",
            model_id=source.get("BIOMIND_LLM_MODEL_ID", LLM_MODEL_ID),
            revision=source.get("BIOMIND_LLM_MODEL_REVISION", LLM_MODEL_REVISION),
            dtype_name=llm_dtype,
            output_dim=None,
        ),
        embeddings=ModelSpec(
            role="embeddings",
            model_id=source.get("BIOMIND_EMBED_MODEL_ID", EMBED_MODEL_ID),
            revision=source.get("BIOMIND_EMBED_MODEL_REVISION", EMBED_MODEL_REVISION),
            dtype_name=embed_dtype,
            output_dim=TEXT_EMBEDDING_DIM,
        ),
        reranker=ModelSpec(
            role="reranker",
            model_id=source.get("BIOMIND_RERANK_MODEL_ID", RERANK_MODEL_ID),
            revision=source.get("BIOMIND_RERANK_MODEL_REVISION", RERANK_MODEL_REVISION),
            dtype_name=rerank_dtype,
            output_dim=1,
        ),
    )


def verify_dnabert2_mps_snapshot(
    model_dir: Path = DNA_MODEL_LOCAL_PATH,
    expected_revision: str = DNA_MODEL_REVISION,
) -> dict[str, object]:
    """Validate the local patched DNABERT-2 snapshot without loading model weights."""
    resolved = model_dir.resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"DNABERT-2 snapshot directory not found: {resolved}")

    required_files = (
        "config.json",
        "configuration_bert.py",
        "bert_layers.py",
        "bert_padding.py",
        "pytorch_model.bin",
        "tokenizer.json",
        "tokenizer_config.json",
        "flash_attn_triton.py",
    )
    missing = [name for name in required_files if not (resolved / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"DNABERT-2 snapshot {resolved} missing required files: {missing}"
        )

    triton_text = (resolved / "flash_attn_triton.py").read_text(encoding="utf-8")
    triton_patched = "flash_attn_qkvpacked_func = None" in triton_text
    if not triton_patched:
        raise ValueError(
            "flash_attn_triton.py does not contain the required MPS fallback patch "
            "('flash_attn_qkvpacked_func = None')."
        )

    recorded_revision: str | None = None
    metadata_file = resolved / ".cache" / "huggingface" / "download" / "config.json.metadata"
    if metadata_file.is_file():
        lines = metadata_file.read_text(encoding="utf-8").splitlines()
        if lines:
            recorded_revision = lines[0].strip()

    revision_matches = (
        recorded_revision == expected_revision if recorded_revision is not None else None
    )

    return {
        "model_dir": str(resolved),
        "triton_fallback_patched": triton_patched,
        "recorded_revision": recorded_revision,
        "expected_revision": expected_revision,
        "revision_matches": revision_matches,
    }
