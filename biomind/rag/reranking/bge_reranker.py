"""Wrapper around BAAI/bge-reranker-base (FP16 cross-encoder relevance logits).

Reranker scores are relevance logits, NOT probabilities of scientific truth.
"""

from __future__ import annotations

import os
from typing import Protocol, Sequence

from biomind.models.config import (
    ModelSpec,
    clear_device_cache,
    get_model_registry,
    is_low_ram_mode,
    resolve_dtype,
)


class RerankerProtocol(Protocol):
    """Minimal reranker interface (easy to fake in unit tests)."""

    model_id: str
    revision: str

    def score(self, query: str, passages: Sequence[str]) -> list[float]: ...


class BgeReranker:
    """Lazy-loading cross-encoder using pinned revision and configurable device/dtype."""

    def __init__(
        self,
        spec: ModelSpec | None = None,
        *,
        device: str | None = None,
        max_length: int = 512,
        unload_after_use: bool | None = None,
    ) -> None:
        registry = get_model_registry()
        chosen = spec or registry.reranker
        self.model_id = chosen.model_id
        self.revision = chosen.revision
        self.dtype_name = chosen.dtype_name
        self.device = device or registry.device
        self.max_length = max_length
        self.unload_after_use = is_low_ram_mode() if unload_after_use is None else unload_after_use
        self._tokenizer = None
        self._model = None

    def unload(self) -> None:
        """Drop reranker weights from memory and release cached MPS/CUDA blocks."""
        self._model = None
        self._tokenizer = None
        clear_device_cache(self.device)

    def _load(self):
        if self._model is not None and self._tokenizer is not None:
            return self._tokenizer, self._model
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        offline = os.environ.get("HF_HUB_OFFLINE", "0") == "1"
        tokenizer = AutoTokenizer.from_pretrained(
            self.model_id,
            revision=self.revision,
            local_files_only=offline,
        )
        model = AutoModelForSequenceClassification.from_pretrained(
            self.model_id,
            revision=self.revision,
            dtype=resolve_dtype(self.dtype_name),
            local_files_only=offline,
        ).to(self.device)
        model.eval()
        self._tokenizer = tokenizer
        self._model = model
        return tokenizer, model

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        import torch

        try:
            tokenizer, model = self._load()
            pairs = [[query, passage] for passage in passages]
            inputs = tokenizer(
                pairs,
                padding=True,
                truncation=True,
                max_length=self.max_length,
                return_tensors="pt",
            ).to(self.device)
            with torch.inference_mode():
                logits = model(**inputs).logits.reshape(-1).float().cpu().tolist()
            del inputs
            return [float(val) for val in logits]
        finally:
            if self.unload_after_use:
                self.unload()
