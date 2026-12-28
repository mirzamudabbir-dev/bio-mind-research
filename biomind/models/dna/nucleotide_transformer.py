"""Nucleotide Transformer v2 500M wrapper for side-by-side genomic comparisons.

Key safeguards:
- Uses pinned Hugging Face revision (`InstaDeepAI/nucleotide-transformer-v2-500m-multi-species`).
- Keeps DNA embedding space (1024-dim) strictly separate from 768-dim DNABERT-2 and 384-dim BGE text vectors.
- Uses attention-mask-aware mean pooling over hidden states.
- Outputs are model-derived numerical signals ONLY — never clinical or disease scores.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from biomind.bioinformatics.sequence import parse_dna_sequence
from biomind.models.config import (
    NT_EMBEDDING_DIM,
    NT_MODEL_ID,
    NT_MODEL_REVISION,
    clear_device_cache,
    is_low_ram_mode,
    resolve_device,
    resolve_dtype,
)

DEFAULT_NT_MAX_TOKENS = 1000


@dataclass(frozen=True)
class NtEmbeddingResult:
    """Pooled Nucleotide Transformer DNA embedding with provenance."""

    model_id: str
    model_revision: str
    device: str
    dtype_name: str
    sequence_length: int
    sequence_checksum: str
    embedding_dim: int
    token_count: int
    truncated: bool
    pooled_embedding: list[float]
    note: str = (
        "Model-derived Nucleotide Transformer signal only. "
        "Do not interpret as a disease or pathogenicity score."
    )


class NucleotideTransformerEncoder:
    """Lazy-loading wrapper around InstaDeepAI Nucleotide Transformer v2 500M."""

    def __init__(
        self,
        *,
        model_id: str = NT_MODEL_ID,
        revision: str = NT_MODEL_REVISION,
        device: str | None = None,
        dtype_name: str = "float32",  # NT-v2 custom RoPE layers keep FP32 buffers
        max_tokens: int = DEFAULT_NT_MAX_TOKENS,
        unload_after_use: bool | None = None,
    ) -> None:
        self.model_id = model_id
        self.model_revision = revision
        self.device = device or resolve_device("auto")
        self.dtype_name = dtype_name
        self.max_tokens = max_tokens
        self.expected_dim = NT_EMBEDDING_DIM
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

        from transformers import AutoModelForMaskedLM, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(
            self.model_id, revision=self.model_revision, trust_remote_code=True
        )
        model = AutoModelForMaskedLM.from_pretrained(
            self.model_id,
            revision=self.model_revision,
            trust_remote_code=True,
            dtype=resolve_dtype(self.dtype_name),
        ).to(self.device)
        model.eval()
        self._tokenizer = tokenizer
        self._model = model
        return tokenizer, model

    def encode_sequence(self, sequence: str) -> NtEmbeddingResult:
        """Compute an attention-masked pooled DNA representation."""
        import torch

        parsed = parse_dna_sequence(sequence, sequence_format="raw", allow_unknown_n=True)
        norm_seq = parsed.normalized_sequence
        checksum = hashlib.sha256(norm_seq.encode("utf-8")).hexdigest()

        try:
            tokenizer, model = self._load()
            raw_tokens = tokenizer(norm_seq, add_special_tokens=True, return_tensors=None)["input_ids"]
            truncated = len(raw_tokens) > self.max_tokens

            encoded = tokenizer(
                norm_seq,
                return_tensors="pt",
                truncation=True,
                max_length=self.max_tokens,
                padding=False,
            ).to(self.device)

            with torch.inference_mode():
                outputs = model(**encoded, output_hidden_states=True)
                hidden = outputs.hidden_states[-1]
                mask = encoded["attention_mask"].unsqueeze(-1).type_as(hidden)
                pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
                vec = pooled[0].float().cpu().tolist()

            return NtEmbeddingResult(
                model_id=self.model_id,
                model_revision=self.model_revision,
                device=self.device,
                dtype_name=self.dtype_name,
                sequence_length=len(norm_seq),
                sequence_checksum=checksum,
                embedding_dim=len(vec),
                token_count=min(len(raw_tokens), self.max_tokens),
                truncated=truncated,
                pooled_embedding=vec,
            )
        finally:
            if self.unload_after_use:
                self.unload()
