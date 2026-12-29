"""DNABERT-S (117M) species-aware DNA embedding wrapper.

Key safeguards:
- Uses `zhihan1996/DNABERT-S` (or patched local/Modal snapshot via `BIOMIND_DNABERT_S_PATH`).
- Keeps its 768-dim species-aware embedding space strictly separate from DNABERT-2
  (768-dim), NT-v2-500M (1024-dim), and BGE text (384-dim) vectors.
- Uses attention-mask-aware mean pooling over last hidden states (never the untrained pooler).
- Outputs are numerical representations for species-aware clustering and reference-panel
  lookup ONLY — never standalone clinical classifications.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Any

from biomind.bioinformatics.sequence import parse_dna_sequence
from biomind.models.config import (
    clear_device_cache,
    is_low_ram_mode,
    resolve_device,
    resolve_dtype,
)

DNABERT_S_MODEL_ID = "zhihan1996/DNABERT-S"
DNABERT_S_EMBEDDING_DIM = 768
DEFAULT_DNABERT_S_MAX_TOKENS = 510


@dataclass(frozen=True)
class DnaBertSEmbeddingResult:
    """Pooled 768-dim species-aware DNABERT-S embedding with provenance."""

    model_id: str
    device: str
    dtype_name: str
    sequence_length: int
    sequence_checksum: str
    embedding_dim: int
    token_count: int
    truncated: bool
    pooled_embedding: list[float]
    note: str = (
        "DNABERT-S species-aware embedding (768-dim, separate vector space from DNABERT-2 "
        "and NT-v2-500M). Use with a curated reference panel or trained head — never "
        "treat raw embeddings as clinical classifications."
    )


class DnaBertSEncoder:
    """Lazy-loading wrapper around zhihan1996/DNABERT-S (117M)."""

    def __init__(
        self,
        *,
        model_path_or_id: str | None = None,
        device: str | None = None,
        dtype_name: str = "float32",
        max_tokens: int = DEFAULT_DNABERT_S_MAX_TOKENS,
        unload_after_use: bool | None = None,
    ) -> None:
        env_path = os.environ.get("BIOMIND_DNABERT_S_PATH", "").strip()
        self.model_path_or_id = model_path_or_id or env_path or DNABERT_S_MODEL_ID
        self.model_id = DNABERT_S_MODEL_ID
        self.device = device or resolve_device("auto")
        self.dtype_name = dtype_name
        self.max_tokens = max_tokens
        self.expected_dim = DNABERT_S_EMBEDDING_DIM
        self.unload_after_use = is_low_ram_mode() if unload_after_use is None else unload_after_use
        self._tokenizer = None
        self._model = None

    def unload(self) -> None:
        self._model = None
        self._tokenizer = None
        clear_device_cache(self.device)

    def _load(self):
        if self._model is not None and self._tokenizer is not None:
            return self._tokenizer, self._model

        from transformers import AutoModel, AutoTokenizer, BertConfig

        tokenizer = AutoTokenizer.from_pretrained(
            self.model_path_or_id, trust_remote_code=True
        )
        config = BertConfig.from_pretrained(
            self.model_path_or_id, trust_remote_code=True
        )
        model = AutoModel.from_pretrained(
            self.model_path_or_id,
            config=config,
            trust_remote_code=True,
            dtype=resolve_dtype(self.dtype_name),
        ).to(self.device)
        model.eval()
        self._tokenizer = tokenizer
        self._model = model
        return tokenizer, model

    def encode_sequence(self, sequence: str) -> DnaBertSEmbeddingResult:
        """Compute attention-masked mean-pooled 768-dim species-aware representation."""
        import torch

        parsed = parse_dna_sequence(sequence, sequence_format="raw", allow_unknown_n=True)
        norm_seq = parsed.normalized_sequence
        checksum = hashlib.sha256(norm_seq.encode("ascii")).hexdigest()

        try:
            tokenizer, model = self._load()
            full_ids = tokenizer(norm_seq, add_special_tokens=False)["input_ids"]
            truncated = len(full_ids) > self.max_tokens

            encoded = tokenizer(
                norm_seq,
                return_tensors="pt",
                truncation=True,
                max_length=self.max_tokens + 2,
                padding=False,
            ).to(self.device)

            with torch.inference_mode():
                outputs = model(**encoded)
                hidden = outputs[0] if isinstance(outputs, tuple) else outputs.last_hidden_state
                mask = encoded["attention_mask"].unsqueeze(-1).type_as(hidden)
                pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
                vec = pooled[0].float().cpu().tolist()

            if len(vec) != self.expected_dim:
                raise RuntimeError(
                    f"Unexpected DNABERT-S embedding size {len(vec)} (expected {self.expected_dim})."
                )

            return DnaBertSEmbeddingResult(
                model_id=self.model_id,
                device=self.device,
                dtype_name=self.dtype_name,
                sequence_length=len(norm_seq),
                sequence_checksum=checksum,
                embedding_dim=len(vec),
                token_count=int(encoded["input_ids"].shape[1]),
                truncated=truncated,
                pooled_embedding=vec,
            )
        finally:
            if self.unload_after_use:
                self.unload()
