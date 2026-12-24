"""Slow smoke test verifying all four preserved BioMind baseline models.

Run explicitly with:
    .venv/bin/python -m pytest -m slow
or with MPS outside a sandboxed shell.
"""

import gc
import os

import pytest
import torch
from sentence_transformers import SentenceTransformer
from transformers import (
    AutoModel,
    AutoModelForCausalLM,
    AutoModelForSequenceClassification,
    AutoTokenizer,
)
from transformers.models.bert.configuration_bert import BertConfig

from biomind.models.config import (
    DNA_EMBEDDING_DIM,
    TEXT_EMBEDDING_DIM,
    get_model_registry,
    resolve_dtype,
    verify_dnabert2_mps_snapshot,
)


def _clear_device_cache(device: torch.device) -> None:
    gc.collect()
    if device.type == "mps":
        torch.mps.empty_cache()
    elif device.type == "cuda":
        torch.cuda.empty_cache()


@pytest.mark.slow
def test_four_model_resident_smoke() -> None:
    """Load all four baseline models in one process and run sequential inference."""
    registry = get_model_registry()
    device = torch.device(registry.device)
    offline = os.environ.get("HF_HUB_OFFLINE", "0") == "1"

    assert registry.dna.local_path is not None
    snapshot = verify_dnabert2_mps_snapshot(
        registry.dna.local_path, expected_revision=registry.dna.revision
    )
    assert snapshot["triton_fallback_patched"] is True

    # 1. DNABERT-2 (FP32, tuple output, attention-mask-aware mean pooling)
    dna_target = registry.dna.load_target
    dna_tokenizer = AutoTokenizer.from_pretrained(dna_target, trust_remote_code=True)
    dna_config = BertConfig.from_pretrained(dna_target)
    dna_model = AutoModel.from_pretrained(
        dna_target,
        config=dna_config,
        trust_remote_code=True,
        dtype=resolve_dtype(registry.dna.dtype_name),
    ).to(device)
    dna_model.eval()

    # 2. Qwen3-0.6B (FP16)
    llm_tokenizer = AutoTokenizer.from_pretrained(
        registry.llm.model_id,
        revision=registry.llm.revision,
        local_files_only=offline,
    )
    llm_model = AutoModelForCausalLM.from_pretrained(
        registry.llm.model_id,
        revision=registry.llm.revision,
        dtype=resolve_dtype(registry.llm.dtype_name),
        local_files_only=offline,
    ).to(device)
    llm_model.eval()

    # 3. BGE-small-en-v1.5 (384-dim SentenceTransformer)
    embed_model = SentenceTransformer(
        registry.embeddings.model_id,
        device=str(device),
        revision=registry.embeddings.revision,
        local_files_only=offline,
    )
    embed_model.eval()

    # 4. BGE-reranker-base (FP16 cross-encoder)
    rerank_tokenizer = AutoTokenizer.from_pretrained(
        registry.reranker.model_id,
        revision=registry.reranker.revision,
        local_files_only=offline,
    )
    rerank_model = AutoModelForSequenceClassification.from_pretrained(
        registry.reranker.model_id,
        revision=registry.reranker.revision,
        dtype=resolve_dtype(registry.reranker.dtype_name),
        local_files_only=offline,
    ).to(device)
    rerank_model.eval()

    # --- Sequential inference checks (all four resident) ---
    dna_inputs = dna_tokenizer("ATCGATCGATCGATCGATCGATCGATCG", return_tensors="pt").to(device)
    with torch.inference_mode():
        dna_outputs = dna_model(**dna_inputs)
    hidden = dna_outputs[0] if isinstance(dna_outputs, tuple) else dna_outputs.last_hidden_state
    mask = dna_inputs["attention_mask"].unsqueeze(-1).to(hidden.dtype)
    pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1)
    assert pooled.shape == (1, DNA_EMBEDDING_DIM)
    assert torch.isfinite(pooled).all()
    del dna_inputs, dna_outputs, hidden, mask, pooled
    _clear_device_cache(device)

    messages = [{"role": "user", "content": "Explain how DNA sequence embeddings work."}]
    prompt = llm_tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
        enable_thinking=False,
    )
    llm_inputs = llm_tokenizer(prompt, return_tensors="pt").to(device)
    with torch.inference_mode():
        llm_outputs = llm_model.generate(
            **llm_inputs,
            max_new_tokens=16,
            do_sample=False,
            pad_token_id=llm_tokenizer.eos_token_id,
        )
    new_tokens = llm_outputs[0][llm_inputs["input_ids"].shape[1] :]
    response = llm_tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
    assert len(response) > 0
    del llm_inputs, llm_outputs, new_tokens
    _clear_device_cache(device)

    texts = [
        "DNA sequence analysis using deep learning.",
        "Genomic variants can affect protein function.",
        "Transformers learn contextual representations.",
    ]
    text_embeddings = embed_model.encode(
        texts,
        batch_size=3,
        convert_to_tensor=True,
        normalize_embeddings=True,
    )
    assert text_embeddings.shape == (3, TEXT_EMBEDDING_DIM)
    norms = torch.norm(text_embeddings.float(), dim=1)
    assert torch.allclose(norms, torch.ones_like(norms), atol=1e-3)
    del text_embeddings
    _clear_device_cache(device)

    query = "How do genetic variants affect diseases?"
    docs = [
        "Genetic variants can influence disease susceptibility.",
        "The weather is sunny today.",
        "DNA mutations may alter protein function.",
    ]
    pairs = [[query, doc] for doc in docs]
    rerank_inputs = rerank_tokenizer(
        pairs, padding=True, truncation=True, return_tensors="pt"
    ).to(device)
    with torch.inference_mode():
        scores = rerank_model(**rerank_inputs).logits.view(-1).float().cpu()
    assert scores.shape == (3,)
    assert torch.isfinite(scores).all()
    assert scores[0].item() > scores[1].item()
    del rerank_inputs, scores
    _clear_device_cache(device)
