"""Wrapper around BAAI/bge-small-en-v1.5 (384-dim scientific text embeddings).

Never mix these 384-dim vectors with 768-dim DNABERT-2 DNA vectors.
"""

from __future__ import annotations

import os
from typing import Protocol, Sequence

from biomind.models.config import (
    TEXT_EMBEDDING_DIM,
    ModelSpec,
    clear_device_cache,
    get_model_registry,
    is_low_ram_mode,
)


class EmbedderProtocol(Protocol):
    """Minimal embedder interface (makes offline unit testing easy)."""

    model_id: str
    revision: str
    dimension: int

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]: ...
    def embed_query(self, query: str) -> list[float]: ...


class BgeTextEmbedder:
    """Lazy-loading SentenceTransformer wrapper using pinned revision and configured device."""

    def __init__(
        self,
        spec: ModelSpec | None = None,
        *,
        device: str | None = None,
        batch_size: int = 8,
        unload_after_use: bool | None = None,
    ) -> None:
        registry = get_model_registry()
        chosen = spec or registry.embeddings
        self.model_id = chosen.model_id
        self.revision = chosen.revision
        self.dimension = TEXT_EMBEDDING_DIM
        self.device = device or registry.device
        self.batch_size = batch_size
        self.unload_after_use = is_low_ram_mode() if unload_after_use is None else unload_after_use
        self._model = None

    def unload(self) -> None:
        """Drop embedder weights from memory and release cached MPS/CUDA blocks."""
        self._model = None
        clear_device_cache(self.device)

    def _load(self):
        if self._model is not None:
            return self._model
        from sentence_transformers import SentenceTransformer

        offline = os.environ.get("HF_HUB_OFFLINE", "0") == "1"
        model = SentenceTransformer(
            self.model_id,
            device=self.device,
            revision=self.revision,
            local_files_only=offline,
        )
        model.eval()
        self._model = model
        return model

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            model = self._load()
            vectors = model.encode(
                list(texts),
                batch_size=self.batch_size,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            result = [row.astype(float).tolist() for row in vectors]
            for vec in result:
                if len(vec) != self.dimension:
                    raise ValueError(
                        f"Expected {self.dimension}-dim text embedding from {self.model_id}, "
                        f"got {len(vec)}."
                    )
            return result
        finally:
            if self.unload_after_use:
                self.unload()

    def embed_query(self, query: str) -> list[float]:
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Search query cannot be empty.")
        return self.embed_texts([cleaned])[0]
