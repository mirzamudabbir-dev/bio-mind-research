"""BioMind — Fast Non-Fine-Tuned Baseline Evaluator (Kaggle Free GPU).

Purpose:
  Produce HONEST, directly comparable non-fine-tuned baselines for your base paper
  and project guide on the EXACT SAME `promoter_all` dataset & split signature
  (`b140cd4e83db05a7`) used by `train_dnabert2_lora.py` and `train_nt500m_lora.py`.

Measures two baselines with ALL transformer weights completely FROZEN (0 LoRA):
  1. Untrained Head (random Linear probe over frozen embeddings -> chance check)
  2. Frozen Embeddings + Logistic Regression Linear Probe (trained ONLY on the
     same 27,000 train embeddings, tuned/checked on 3,000 val, scored on 1,584 test)

This directly proves whether LoRA fine-tuning improves over untuned embeddings.

Run on Kaggle (GPU T4, ~3–6 min total for DNABERT-2; ~6–12 min for both):
  Cell 1:
    !pip install -q "transformers>=4.51,<5" "datasets>=3.0" "scikit-learn>=1.5" \
        "einops>=0.8" "huggingface-hub>=0.28"
  Cell 2:
    Paste this script (set BIOMIND_EVAL_NT=1 to also benchmark frozen NT-v2-500M).
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import time
from pathlib import Path

import numpy as np
import torch
from datasets import load_dataset
from huggingface_hub import snapshot_download
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    f1_score,
    matthews_corrcoef,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModel, AutoModelForMaskedLM, AutoTokenizer

DATASET_ID = "InstaDeepAI/nucleotide_transformer_downstream_tasks_revised"
TASK_NAME = os.environ.get("BIOMIND_TASK_NAME", "promoter_all")
VAL_FRACTION = 0.10
SEED = 42
BATCH_SIZE = 64
EVAL_NT = os.environ.get("BIOMIND_EVAL_NT", "0").strip().lower() in {"1", "true", "yes"}

DNABERT_ID = "zhihan1996/DNABERT-2-117M"
DNABERT_REV = "7bce263b15377fc15361f52cfab88f8b586abda0"
NT_ID = "InstaDeepAI/nucleotide-transformer-v2-500m-multi-species"
NT_REV = "06615c1660c892fc199840c18123f8385b3542a8"

WORK_DIR = Path(os.environ.get("BIOMIND_WORK_DIR", "/kaggle/working"))
OUT_JSON = WORK_DIR / "dna_baselines_promoter_all.json"


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_splits():
    ds = load_dataset(DATASET_ID)

    def pick(split_ds):
        return [(r["sequence"].upper(), int(r["label"])) for r in split_ds if r["task"] == TASK_NAME]

    train_all = pick(ds["train"])
    test_rows = pick(ds["test"])
    seqs = [s for s, _ in train_all]
    labels = [y for _, y in train_all]
    train_idx, val_idx = train_test_split(
        list(range(len(train_all))), test_size=VAL_FRACTION, random_state=SEED, stratify=labels
    )
    train_rows = [(seqs[i], labels[i]) for i in train_idx]
    val_rows = [(seqs[i], labels[i]) for i in val_idx]
    sig = hashlib.sha256(
        json.dumps(
            {
                "dataset": DATASET_ID,
                "task": TASK_NAME,
                "seed": SEED,
                "n_train": len(train_rows),
                "n_val": len(val_rows),
                "n_test": len(test_rows),
                "first_test": test_rows[0][0][:40] if test_rows else "",
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:16]
    return train_rows, val_rows, test_rows, sig


class SeqDS(Dataset):
    def __init__(self, rows, tokenizer, max_length):
        self.rows = rows
        self.tokenizer = tokenizer
        self.max_length = max_length

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        seq, y = self.rows[i]
        enc = self.tokenizer(seq, truncation=True, max_length=self.max_length, padding="max_length", return_tensors="pt")
        return {
            "input_ids": enc["input_ids"].squeeze(0),
            "attention_mask": enc["attention_mask"].squeeze(0),
            "label": y,
        }


def compute_metrics(y_true: np.ndarray, y_prob: np.ndarray) -> dict[str, float]:
    y_pred = (y_prob >= 0.5).astype(int)
    return {
        "auroc": round(float(roc_auc_score(y_true, y_prob)), 5),
        "auprc": round(float(average_precision_score(y_true, y_prob)), 5),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 5),
        "mcc": round(float(matthews_corrcoef(y_true, y_pred)), 5),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 5),
        "brier_score": round(float(brier_score_loss(y_true, y_prob)), 5),
    }


@torch.no_grad()
def extract_embeddings(model, rows, tokenizer, max_length, device, is_mlm=False):
    model.eval()
    loader = DataLoader(SeqDS(rows, tokenizer, max_length), batch_size=BATCH_SIZE, shuffle=False, num_workers=2)
    embs, labels = [], []
    for batch in loader:
        ids = batch["input_ids"].to(device)
        mask = batch["attention_mask"].to(device)
        with torch.amp.autocast("cuda", enabled=device.type == "cuda" and not is_mlm, dtype=torch.float16):
            if is_mlm:
                out = model(input_ids=ids, attention_mask=mask, output_hidden_states=True)
                hidden = out.hidden_states[-1]
            else:
                out = model(input_ids=ids, attention_mask=mask)
                hidden = out[0] if isinstance(out, tuple) else out.last_hidden_state
            m = mask.unsqueeze(-1).type_as(hidden)
            pooled = (hidden * m).sum(dim=1) / m.sum(dim=1).clamp(min=1e-6)
        embs.append(pooled.float().cpu().numpy())
        labels.append(np.array(batch["label"]))
    return np.concatenate(embs, axis=0), np.concatenate(labels, axis=0)


def eval_frozen_model(name, model, tokenizer, max_length, splits, device, is_mlm=False):
    t0 = time.time()
    train_rows, val_rows, test_rows = splits
    print(f"\n[{name}] Extracting frozen embeddings...")
    X_tr, y_tr = extract_embeddings(model, train_rows, tokenizer, max_length, device, is_mlm=is_mlm)
    X_va, y_va = extract_embeddings(model, val_rows, tokenizer, max_length, device, is_mlm=is_mlm)
    X_te, y_te = extract_embeddings(model, test_rows, tokenizer, max_length, device, is_mlm=is_mlm)

    # 1. Untrained random linear head (sanity chance baseline)
    rng = np.random.default_rng(SEED)
    w = rng.normal(0, 1.0 / np.sqrt(X_te.shape[1]), size=(X_te.shape[1],))
    logits_rand = X_te @ w
    probs_rand = 1.0 / (1.0 + np.exp(-np.clip(logits_rand, -20, 20)))
    random_head_metrics = compute_metrics(y_te, probs_rand)

    # 2. Frozen embeddings + Logistic Regression Linear Probe
    scaler = StandardScaler()
    X_tr_s = scaler.fit_transform(X_tr)
    X_va_s = scaler.transform(X_va)
    X_te_s = scaler.transform(X_te)

    best_c, best_val_mcc, best_clf = 1.0, -2.0, None
    for c in (0.01, 0.1, 1.0, 10.0):
        clf = LogisticRegression(C=c, max_iter=1000, random_state=SEED)
        clf.fit(X_tr_s, y_tr)
        val_prob = clf.predict_proba(X_va_s)[:, 1]
        val_mcc = matthews_corrcoef(y_va, (val_prob >= 0.5).astype(int))
        if val_mcc > best_val_mcc:
            best_val_mcc, best_c, best_clf = val_mcc, c, clf

    test_prob = best_clf.predict_proba(X_te_s)[:, 1]
    probe_metrics = compute_metrics(y_te, test_prob)
    elapsed = round(time.time() - t0, 1)

    print(f"[{name}] Untrained head TEST: {random_head_metrics}")
    print(f"[{name}] Frozen Linear Probe (C={best_c}) TEST: {probe_metrics} ({elapsed}s)")
    return {
        "embedding_dim": int(X_te.shape[1]),
        "untrained_random_head_test": random_head_metrics,
        "frozen_linear_probe_best_C": best_c,
        "frozen_linear_probe_val_mcc": round(float(best_val_mcc), 5),
        "frozen_linear_probe_test": probe_metrics,
        "elapsed_seconds": elapsed,
    }


def main():
    set_seed(SEED)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}")
    train_rows, val_rows, test_rows, sig = load_splits()
    print(f"Splits: train={len(train_rows)}, val={len(val_rows)}, test={len(test_rows)} (sig={sig})")

    results = {
        "dataset_id": DATASET_ID,
        "task_name": TASK_NAME,
        "split_signature": sig,
        "seed": SEED,
        "baselines": {},
    }

    # DNABERT-2-117M (patched PyTorch attention)
    dnabert_dir = WORK_DIR / "_cache_dnabert2"
    if not (dnabert_dir / "config.json").is_file():
        snapshot_download(repo_id=DNABERT_ID, revision=DNABERT_REV, local_dir=str(dnabert_dir))
    triton_file = dnabert_dir / "flash_attn_triton.py"
    if triton_file.is_file():
        triton_file.write_text("# Fallback patch\nflash_attn_qkvpacked_func = None\n", encoding="utf-8")
    tok_d = AutoTokenizer.from_pretrained(str(dnabert_dir), trust_remote_code=True)
    mod_d = AutoModel.from_pretrained(str(dnabert_dir), trust_remote_code=True).to(device)
    results["baselines"]["dnabert2_117m"] = eval_frozen_model(
        "DNABERT-2-117M (Frozen)", mod_d, tok_d, 256, (train_rows, val_rows, test_rows), device, is_mlm=False
    )
    del mod_d
    if device.type == "cuda":
        torch.cuda.empty_cache()

    if EVAL_NT:
        tok_n = AutoTokenizer.from_pretrained(NT_ID, revision=NT_REV, trust_remote_code=True)
        mod_n = AutoModelForMaskedLM.from_pretrained(
            NT_ID, revision=NT_REV, trust_remote_code=True, torch_dtype=torch.float32
        ).to(device)
        results["baselines"]["nt_v2_500m"] = eval_frozen_model(
            "NT-v2-500M (Frozen)", mod_n, tok_n, 128, (train_rows, val_rows, test_rows), device, is_mlm=True
        )

    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nDONE! Saved baseline metrics to: {OUT_JSON}")


if __name__ == "__main__":
    main()
