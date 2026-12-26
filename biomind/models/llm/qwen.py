"""Reusable wrapper around Qwen/Qwen3-0.6B (FP16 baseline).

Preserves the tested chat-template settings (enable_thinking=False) and detects
when output hits max_new_tokens so truncated reports are clearly flagged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

from biomind.models.config import (
    ModelSpec,
    clear_device_cache,
    get_model_registry,
    is_low_ram_mode,
    resolve_dtype,
)


@dataclass(frozen=True)
class GenerationResult:
    """Generated text plus model metadata and truncation flag."""

    text: str
    model_id: str
    model_revision: str
    device: str
    dtype_name: str
    generated_tokens: int
    max_new_tokens: int
    is_truncated: bool


class TextGeneratorProtocol(Protocol):
    """Minimal text generation interface (makes offline unit testing easy)."""

    model_id: str
    revision: str

    def generate(
        self, prompt: str, *, max_new_tokens: int = 350, system_prompt: str | None = None
    ) -> GenerationResult: ...


class QwenTextGenerator:
    """Lazy-loading Qwen3-0.6B wrapper with deterministic greedy decoding."""

    def __init__(
        self,
        spec: ModelSpec | None = None,
        *,
        device: str | None = None,
        max_input_tokens: int = 4096,
        unload_after_use: bool | None = None,
    ) -> None:
        registry = get_model_registry()
        chosen = spec or registry.llm
        self.model_id = chosen.model_id
        self.revision = chosen.revision
        self.dtype_name = chosen.dtype_name
        self.device = device or registry.device
        self.max_input_tokens = max_input_tokens
        self.unload_after_use = is_low_ram_mode() if unload_after_use is None else unload_after_use
        self._tokenizer = None
        self._model = None

    def unload(self) -> None:
        """Drop Qwen weights from memory and release cached MPS/CUDA blocks."""
        self._model = None
        self._tokenizer = None
        clear_device_cache(self.device)

    def _load(self):
        if self._model is not None and self._tokenizer is not None:
            return self._tokenizer, self._model
        from transformers import AutoModelForCausalLM, AutoTokenizer

        offline = os.environ.get("HF_HUB_OFFLINE", "0") == "1"
        tokenizer = AutoTokenizer.from_pretrained(
            self.model_id,
            revision=self.revision,
            local_files_only=offline,
        )
        model = AutoModelForCausalLM.from_pretrained(
            self.model_id,
            revision=self.revision,
            dtype=resolve_dtype(self.dtype_name),
            local_files_only=offline,
        ).to(self.device)
        model.eval()
        self._tokenizer = tokenizer
        self._model = model
        return tokenizer, model

    def generate(
        self,
        prompt: str,
        *,
        max_new_tokens: int = 350,
        system_prompt: str | None = None,
    ) -> GenerationResult:
        """Generate a deterministic response and report whether output was cut off."""
        import torch

        cleaned = prompt.strip()
        if not cleaned:
            raise ValueError("Prompt cannot be empty.")

        try:
            tokenizer, model = self._load()
            messages: list[dict[str, str]] = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt.strip()})
            messages.append({"role": "user", "content": cleaned})

            rendered = tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
            inputs = tokenizer(
                rendered,
                return_tensors="pt",
                truncation=True,
                max_length=self.max_input_tokens,
            ).to(self.device)

            with torch.inference_mode():
                outputs = model.generate(
                    **inputs,
                    max_new_tokens=max_new_tokens,
                    do_sample=False,
                    use_cache=True,
                    pad_token_id=tokenizer.eos_token_id,
                )

            new_tokens = outputs[0][inputs["input_ids"].shape[1] :]
            token_count = int(new_tokens.shape[0])
            text = tokenizer.decode(new_tokens, skip_special_tokens=True).strip()

            eos_id = tokenizer.eos_token_id
            ended_with_eos = (
                eos_id is not None and token_count > 0 and int(new_tokens[-1].item()) == int(eos_id)
            )
            is_truncated = token_count >= max_new_tokens and not ended_with_eos

            del inputs, outputs, new_tokens
            return GenerationResult(
                text=text,
                model_id=self.model_id,
                model_revision=self.revision,
                device=self.device,
                dtype_name=self.dtype_name,
                generated_tokens=token_count,
                max_new_tokens=max_new_tokens,
                is_truncated=is_truncated,
            )
        finally:
            if self.unload_after_use:
                self.unload()
