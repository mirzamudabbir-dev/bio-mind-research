"""Reusable DNABERT-2 wrapper preserving the tested Apple Silicon snapshot.

Key safeguards:
- Uses models/dnabert2-mps (pinned revision + Triton fallback patch).
- Keeps FP32 precision default and handles tuple outputs via outputs[0].
- Uses attention-mask-aware mean pooling (never the untrained pooler head).
- Slices long DNA strings using real tokenizer token counts while keeping
  exact 1-based start/end positions so nothing is silently cut off.
- Embedding differences are model-derived signals ONLY, never disease scores.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Any

from biomind.bioinformatics.sequence import parse_dna_sequence
from biomind.models.config import (
    DNA_EMBEDDING_DIM,
    ModelSpec,
    clear_device_cache,
    get_model_registry,
    is_low_ram_mode,
    resolve_dtype,
    verify_dnabert2_mps_snapshot,
)

DEFAULT_MAX_TOKENS = 510  # Leaves room for [CLS] and [SEP] inside 512 limit
DEFAULT_OVERLAP_TOKENS = 50


@dataclass(frozen=True)
class DnaWindow:
    """One token-safe slice of a DNA string with exact 1-based positions."""

    window_index: int
    start_pos: int
    end_pos: int
    sequence: str
    token_count: int
    strand: str = "+"


@dataclass(frozen=True)
class DnaEmbeddingResult:
    """768-dim DNA representation plus model version and window metadata."""

    model_id: str
    model_revision: str
    device: str
    dtype_name: str
    sequence_length: int
    sequence_checksum: str
    embedding_dim: int
    pooled_embedding: list[float]
    window_embeddings: list[list[float]]
    windows: list[DnaWindow]
    note: str = (
        "Model-derived numerical representation only. "
        "Do not interpret as a disease or pathogenicity score."
    )


@dataclass(frozen=True)
class VariantSequenceComparison:
    """Side-by-side DNABERT-2 embeddings for an original vs changed DNA window."""

    reference: DnaEmbeddingResult
    alternate: DnaEmbeddingResult
    cosine_similarity: float
    l2_distance: float
    interpretation_warning: str = (
        "Embedding differences are computational signals only, "
        "not proof of disease or pathogenicity."
    )


def _count_tokens(tokenizer: Any, sequence: str) -> int:
    encoded = tokenizer(sequence, add_special_tokens=False)
    ids = encoded["input_ids"]
    return len(ids)


def build_token_aware_windows(
    sequence: str,
    tokenizer: Any,
    *,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
    strand: str = "+",
) -> list[DnaWindow]:
    """Split DNA into overlapping windows that fit inside max_tokens with exact positions."""
    if max_tokens < 4:
        raise ValueError("max_tokens must be at least 4.")
    if overlap_tokens < 0 or overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be >= 0 and smaller than max_tokens.")
    if strand not in {"+", "-"}:
        raise ValueError("strand must be '+' or '-'.")

    parsed = parse_dna_sequence(sequence, sequence_format="raw", allow_unknown_n=True)
    seq = parsed.normalized_sequence

    total_tokens = _count_tokens(tokenizer, seq)
    if total_tokens <= max_tokens:
        return [
            DnaWindow(
                window_index=0,
                start_pos=1,
                end_pos=len(seq),
                sequence=seq,
                token_count=total_tokens,
                strand=strand,
            )
        ]

    # Preferred path: use real token-to-character offset mapping when supported.
    windows: list[DnaWindow] = []
    try:
        encoded = tokenizer(
            seq,
            add_special_tokens=False,
            return_offsets_mapping=True,
        )
        offsets = encoded.get("offset_mapping")
        if offsets and len(offsets) == total_tokens:
            step = max_tokens - overlap_tokens
            idx = 0
            while idx < len(offsets):
                end_idx = min(idx + max_tokens, len(offsets))
                char_start = int(offsets[idx][0])
                char_end = int(offsets[end_idx - 1][1])
                chunk_seq = seq[char_start:char_end]
                if chunk_seq:
                    windows.append(
                        DnaWindow(
                            window_index=len(windows),
                            start_pos=char_start + 1,
                            end_pos=char_end,
                            sequence=chunk_seq,
                            token_count=end_idx - idx,
                            strand=strand,
                        )
                    )
                if end_idx >= len(offsets):
                    break
                idx += step
            return windows
    except Exception:
        windows = []

    # Safe fallback: shrink character span until actual token count fits max_tokens.
    char_start = 0
    approx_chars_per_token = max(1, len(seq) // max(total_tokens, 1))
    est_chars = max(16, approx_chars_per_token * max_tokens)
    overlap_chars = max(1, approx_chars_per_token * overlap_tokens)

    while char_start < len(seq):
        char_end = min(char_start + est_chars, len(seq))
        chunk_seq = seq[char_start:char_end]
        tok_count = _count_tokens(tokenizer, chunk_seq)

        while tok_count > max_tokens and len(chunk_seq) > 1:
            char_end = char_start + max(1, int(len(chunk_seq) * 0.8))
            chunk_seq = seq[char_start:char_end]
            tok_count = _count_tokens(tokenizer, chunk_seq)

        windows.append(
            DnaWindow(
                window_index=len(windows),
                start_pos=char_start + 1,
                end_pos=char_end,
                sequence=chunk_seq,
                token_count=tok_count,
                strand=strand,
            )
        )
        if char_end >= len(seq):
            break
        char_start = max(char_end - overlap_chars, char_start + 1)

    return windows


def _vector_metrics(a: list[float], b: list[float]) -> tuple[float, float]:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    cos = (dot / (na * nb)) if (na > 0.0 and nb > 0.0) else 0.0
    l2 = math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
    return float(cos), float(l2)


class DnaBert2Encoder:
    """Lazy-loading wrapper around the preserved local DNABERT-2 snapshot."""

    def __init__(
        self,
        spec: ModelSpec | None = None,
        *,
        device: str | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
        unload_after_use: bool | None = None,
    ) -> None:
        registry = get_model_registry()
        chosen = spec or registry.dna
        self.spec = chosen
        self.model_id = chosen.model_id
        self.model_revision = chosen.revision
        self.dtype_name = chosen.dtype_name
        self.device = device or registry.device
        self.embedding_dim = DNA_EMBEDDING_DIM
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens
        self.unload_after_use = is_low_ram_mode() if unload_after_use is None else unload_after_use
        self._tokenizer = None
        self._model = None

    def unload(self) -> None:
        """Drop model weights from memory and release cached MPS/CUDA blocks."""
        self._model = None
        self._tokenizer = None
        clear_device_cache(self.device)

    def _load(self):
        if self._model is not None and self._tokenizer is not None:
            return self._tokenizer, self._model

        from transformers import AutoModel, AutoTokenizer
        from transformers.models.bert.configuration_bert import BertConfig

        if self.spec.local_path is not None:
            verify_dnabert2_mps_snapshot(
                self.spec.local_path, expected_revision=self.model_revision
            )

        target = self.spec.load_target
        load_kwargs: dict[str, Any] = {}
        if self.spec.local_path is None:
            load_kwargs["revision"] = self.model_revision

        tokenizer = AutoTokenizer.from_pretrained(
            target, trust_remote_code=True, **load_kwargs
        )
        config = BertConfig.from_pretrained(target, **load_kwargs)
        model = AutoModel.from_pretrained(
            target,
            config=config,
            trust_remote_code=True,
            dtype=resolve_dtype(self.dtype_name),
            **load_kwargs,
        ).to(self.device)
        model.eval()
        self._tokenizer = tokenizer
        self._model = model
        return tokenizer, model

    def encode_sequence(self, sequence: str, *, strand: str = "+") -> DnaEmbeddingResult:
        """Compute token-aware 768-dim DNABERT-2 embeddings for a DNA sequence."""
        import torch

        parsed = parse_dna_sequence(sequence, sequence_format="raw", allow_unknown_n=True)
        try:
            tokenizer, model = self._load()

            windows = build_token_aware_windows(
                parsed.normalized_sequence,
                tokenizer,
                max_tokens=self.max_tokens,
                overlap_tokens=self.overlap_tokens,
                strand=strand,
            )

            window_vectors: list[list[float]] = []
            for win in windows:
                inputs = tokenizer(
                    win.sequence,
                    return_tensors="pt",
                    truncation=True,
                    max_length=self.max_tokens + 2,
                ).to(self.device)

                with torch.inference_mode():
                    outputs = model(**inputs)

                # Preserved DNABERT-2 tuple output handling
                hidden = outputs[0] if isinstance(outputs, tuple) else outputs.last_hidden_state
                mask = inputs["attention_mask"].unsqueeze(-1).to(hidden.dtype)
                pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1)
                vec = pooled.squeeze(0).float().cpu().tolist()

                if len(vec) != self.embedding_dim:
                    raise ValueError(
                        f"Expected {self.embedding_dim}-dim DNA vector, got {len(vec)}."
                    )
                if not all(math.isfinite(x) for x in vec):
                    raise ValueError("DNABERT-2 returned NaN or infinite values.")
                window_vectors.append(vec)

                del inputs, outputs, hidden, mask, pooled

            avg_vector = [
                sum(vec[i] for vec in window_vectors) / len(window_vectors)
                for i in range(self.embedding_dim)
            ]
            checksum = hashlib.sha256(parsed.normalized_sequence.encode("ascii")).hexdigest()

            return DnaEmbeddingResult(
                model_id=self.model_id,
                model_revision=self.model_revision,
                device=self.device,
                dtype_name=self.dtype_name,
                sequence_length=parsed.length,
                sequence_checksum=checksum,
                embedding_dim=self.embedding_dim,
                pooled_embedding=avg_vector,
                window_embeddings=window_vectors,
                windows=windows,
            )
        finally:
            if self.unload_after_use:
                self.unload()

    def compare_ref_and_alt(
        self, reference_sequence: str, alternate_sequence: str, *, strand: str = "+"
    ) -> VariantSequenceComparison:
        """Encode reference and alternate DNA windows with identical preprocessing."""
        ref_res = self.encode_sequence(reference_sequence, strand=strand)
        alt_res = self.encode_sequence(alternate_sequence, strand=strand)
        cos, l2 = _vector_metrics(ref_res.pooled_embedding, alt_res.pooled_embedding)
        return VariantSequenceComparison(
            reference=ref_res,
            alternate=alt_res,
            cosine_similarity=cos,
            l2_distance=l2,
        )
