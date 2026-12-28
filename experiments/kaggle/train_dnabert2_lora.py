"""BioMind — Kaggle Free-GPU LoRA Fine-Tuning for DNABERT-2 (117M).

Run on Kaggle (free tier, 30 hrs/week):
  Settings -> Accelerator: GPU T4 x2 (or GPU P100) | Internet: ON
  Cell 1:
    !pip uninstall -y -q torchao
    !pip install -q "transformers>=4.51,<5" "peft>=0.14,<0.18" "datasets>=3.0" \
        "scikit-learn>=1.5" "accelerate>=1.0" "einops>=0.8" "huggingface-hub>=0.28"
  Cell 2:
    Paste this entire file (or upload & run `!python train_dnabert2_lora.py`).

What this script does (plain language):
  1. Downloads pinned `zhihan1996/DNABERT-2-117M` and disables broken Triton
     kernels so it runs cleanly on standard PyTorch attention on Kaggle GPUs.
  2. Loads the public DNA promoter benchmark (`promoter_all` from
     `InstaDeepAI/nucleotide_transformer_downstream_tasks_revised`).
     Uses the EXACT same seed and train/val/test split as `train_nt500m_lora.py`
     so DNABERT-2 and Nucleotide Transformer 500M can be compared fairly.
  3. Attaches small LoRA adapters + a binary classification head using
     attention-masked mean pooling (matching BioMind's inference wrapper).
  4. Evaluates AUROC, AUPRC, F1, MCC, Accuracy, and Brier score (calibration).
  5. Saves adapter weights + head + metrics and zips them to:
       /kaggle/working/dnabert2_lora_adapter.zip

Safety:
  - Does NOT use AlphaGenome outputs (research license forbids ML training).
  - Research benchmark only — NOT a clinical diagnostic model.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import shutil
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from datasets import load_dataset
from huggingface_hub import snapshot_download
from peft import LoraConfig, get_peft_model
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    f1_score,
    matthews_corrcoef,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModel, AutoTokenizer, get_cosine_schedule_with_warmup

# ---------------------------------------------------------------------------
# Configuration (pinned to match BioMind deploy/modal_app.py)
# ---------------------------------------------------------------------------
MODEL_ID = "zhihan1996/DNABERT-2-117M"
MODEL_REVISION = "7bce263b15377fc15361f52cfab88f8b586abda0"

DATASET_ID = "InstaDeepAI/nucleotide_transformer_downstream_tasks_revised"
TASK_NAME = os.environ.get("BIOMIND_TASK_NAME", "promoter_all")
VAL_FRACTION = 0.10
SEED = 42

# Hyperparameters sized cleanly for Kaggle T4 (16 GB VRAM)
MAX_LENGTH = 256  # Promoter sequences are 300 bp (~65–90 BPE tokens)
BATCH_SIZE = int(os.environ.get("BIOMIND_BATCH_SIZE", "32"))
EPOCHS = int(os.environ.get("BIOMIND_EPOCHS", "5"))
LEARNING_RATE = float(os.environ.get("BIOMIND_LR", "2e-4"))
HEAD_LR = float(os.environ.get("BIOMIND_HEAD_LR", "1e-3"))
LORA_R = 16
LORA_ALPHA = 32
LORA_DROPOUT = 0.05
# Optional cap for quick smoke tests (set to e.g. 500 to test in ~2 minutes)
MAX_TRAIN_SAMPLES = int(os.environ["BIOMIND_MAX_TRAIN"]) if os.environ.get("BIOMIND_MAX_TRAIN") else None
MAX_EVAL_SAMPLES = int(os.environ["BIOMIND_MAX_EVAL"]) if os.environ.get("BIOMIND_MAX_EVAL") else None

WORK_DIR = Path(os.environ.get("BIOMIND_WORK_DIR", "/kaggle/working"))
LOCAL_MODEL_DIR = WORK_DIR / "_cache_dnabert2"
OUT_DIR = WORK_DIR / "dnabert2_lora_adapter"
ZIP_PATH = WORK_DIR / "dnabert2_lora_adapter.zip"


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def prepare_patched_dnabert2(target_dir: Path) -> Path:
    """Download pinned DNABERT-2 snapshot and apply safe PyTorch attention patch."""
    if not (target_dir / "config.json").is_file():
        print(f"Downloading {MODEL_ID} @ {MODEL_REVISION[:8]}...")
        snapshot_download(
            repo_id=MODEL_ID,
            revision=MODEL_REVISION,
            local_dir=str(target_dir),
        )
    triton_file = target_dir / "flash_attn_triton.py"
    if triton_file.is_file():
        triton_file.write_text(
            "# Kaggle CUDA/PyTorch-compatible Triton fallback\n"
            "flash_attn_qkvpacked_func = None\n",
            encoding="utf-8",
        )
        print("Applied flash_attn_triton.py fallback patch (uses safe PyTorch attention).")
    return target_dir


def load_benchmark_splits() -> tuple[list[tuple[str, int]], list[tuple[str, int]], list[tuple[str, int]], str]:
    """Load task and build deterministic stratified train/val/test splits."""
    print(f"Loading dataset {DATASET_ID} (task={TASK_NAME})...")
    ds = load_dataset(DATASET_ID)

    def filter_task(split_ds):
        if "task" in split_ds.column_names:
            rows = [(r["sequence"].upper(), int(r["label"])) for r in split_ds if r["task"] == TASK_NAME]
            if not rows:
                available = sorted(set(split_ds["task"]))
                raise ValueError(f"Task '{TASK_NAME}' not found. Available: {available}")
            return rows
        return [(r["sequence"].upper(), int(r["label"])) for r in split_ds]

    train_all = filter_task(ds["train"])
    test_rows = filter_task(ds["test"])

    seqs = [s for s, _ in train_all]
    labels = [y for _, y in train_all]
    idx = list(range(len(train_all)))
    train_idx, val_idx = train_test_split(
        idx, test_size=VAL_FRACTION, random_state=SEED, stratify=labels
    )
    train_rows = [(seqs[i], labels[i]) for i in train_idx]
    val_rows = [(seqs[i], labels[i]) for i in val_idx]

    if MAX_TRAIN_SAMPLES:
        train_rows = train_rows[:MAX_TRAIN_SAMPLES]
    if MAX_EVAL_SAMPLES:
        val_rows = val_rows[:MAX_EVAL_SAMPLES]
        test_rows = test_rows[:MAX_EVAL_SAMPLES]

    split_sig = hashlib.sha256(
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

    print(f"Splits ready: train={len(train_rows)}, val={len(val_rows)}, test={len(test_rows)} (sig={split_sig})")
    return train_rows, val_rows, test_rows, split_sig


class DnaDataset(Dataset):
    def __init__(self, rows: list[tuple[str, int]], tokenizer, max_length: int):
        self.rows = rows
        self.tokenizer = tokenizer
        self.max_length = max_length

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        seq, label = self.rows[idx]
        enc = self.tokenizer(
            seq,
            truncation=True,
            max_length=self.max_length,
            padding="max_length",
            return_tensors="pt",
        )
        return {
            "input_ids": enc["input_ids"].squeeze(0),
            "attention_mask": enc["attention_mask"].squeeze(0),
            "label": torch.tensor(label, dtype=torch.long),
        }


def detect_lora_targets(model: nn.Module) -> list[str]:
    """Automatically detect attention projection module names on DNABERT-2."""
    suffixes = set()
    for name, mod in model.named_modules():
        if isinstance(mod, nn.Linear):
            suffixes.add(name.split(".")[-1])
    for candidate in (["Wqkv", "wo"], ["query", "key", "value"], ["q_proj", "k_proj", "v_proj"]):
        present = [c for c in candidate if c in suffixes]
        if len(present) >= 2:
            print(f"Auto-detected LoRA target modules: {present}")
            return present
    raise RuntimeError(f"Could not detect LoRA target modules. Available linear names: {sorted(suffixes)}")


class DnaClassifier(nn.Module):
    """Attention-masked mean pooling + linear head on top of LoRA-wrapped DNABERT-2."""

    def __init__(self, encoder: nn.Module, hidden_size: int = 768, num_labels: int = 2, dropout: float = 0.1):
        super().__init__()
        self.encoder = encoder
        self.dropout = nn.Dropout(dropout)
        self.classifier = nn.Linear(hidden_size, num_labels)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        hidden = outputs[0] if isinstance(outputs, tuple) else outputs.last_hidden_state
        mask = attention_mask.unsqueeze(-1).type_as(hidden)
        pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
        return self.classifier(self.dropout(pooled))


@dataclass
class EvalMetrics:
    loss: float
    auroc: float
    auprc: float
    f1: float
    mcc: float
    accuracy: float
    brier_score: float


@torch.no_grad()
def evaluate(model: DnaClassifier, loader: DataLoader, device: torch.device) -> EvalMetrics:
    model.eval()
    criterion = nn.CrossEntropyLoss()
    total_loss = 0.0
    all_probs: list[float] = []
    all_labels: list[int] = []

    for batch in loader:
        ids = batch["input_ids"].to(device)
        mask = batch["attention_mask"].to(device)
        labels = batch["label"].to(device)
        with torch.amp.autocast("cuda", enabled=device.type == "cuda", dtype=torch.float16):
            logits = model(ids, mask)
            loss = criterion(logits, labels)
        total_loss += float(loss.item()) * labels.size(0)
        probs = torch.softmax(logits.float(), dim=-1)[:, 1].cpu().numpy()
        all_probs.extend(probs.tolist())
        all_labels.extend(labels.cpu().numpy().tolist())

    y_true = np.array(all_labels)
    y_prob = np.array(all_probs)
    y_pred = (y_prob >= 0.5).astype(int)
    unique_classes = len(np.unique(y_true))

    return EvalMetrics(
        loss=round(total_loss / max(len(y_true), 1), 5),
        auroc=round(float(roc_auc_score(y_true, y_prob)), 5) if unique_classes == 2 else float("nan"),
        auprc=round(float(average_precision_score(y_true, y_prob)), 5) if unique_classes == 2 else float("nan"),
        f1=round(float(f1_score(y_true, y_pred, zero_division=0)), 5),
        mcc=round(float(matthews_corrcoef(y_true, y_pred)), 5),
        accuracy=round(float(accuracy_score(y_true, y_pred)), 5),
        brier_score=round(float(brier_score_loss(y_true, y_prob)), 5),
    )


def main() -> None:
    set_seed(SEED)
    start_time = time.time()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}" + (f" ({torch.cuda.get_device_name(0)})" if device.type == "cuda" else ""))

    model_dir = prepare_patched_dnabert2(LOCAL_MODEL_DIR)
    train_rows, val_rows, test_rows, split_sig = load_benchmark_splits()

    tokenizer = AutoTokenizer.from_pretrained(str(model_dir), trust_remote_code=True)
    base_encoder = AutoModel.from_pretrained(str(model_dir), trust_remote_code=True)
    target_modules = detect_lora_targets(base_encoder)

    lora_cfg = LoraConfig(
        r=LORA_R,
        lora_alpha=LORA_ALPHA,
        lora_dropout=LORA_DROPOUT,
        target_modules=target_modules,
        bias="none",
    )
    peft_encoder = get_peft_model(base_encoder, lora_cfg)
    peft_encoder.print_trainable_parameters()

    hidden_size = int(getattr(base_encoder.config, "hidden_size", 768))
    model = DnaClassifier(peft_encoder, hidden_size=hidden_size, num_labels=2).to(device)

    train_loader = DataLoader(DnaDataset(train_rows, tokenizer, MAX_LENGTH), batch_size=BATCH_SIZE, shuffle=True, num_workers=2, pin_memory=True)
    val_loader = DataLoader(DnaDataset(val_rows, tokenizer, MAX_LENGTH), batch_size=BATCH_SIZE * 2, shuffle=False, num_workers=2, pin_memory=True)
    test_loader = DataLoader(DnaDataset(test_rows, tokenizer, MAX_LENGTH), batch_size=BATCH_SIZE * 2, shuffle=False, num_workers=2, pin_memory=True)

    lora_params = [p for p in model.encoder.parameters() if p.requires_grad]
    head_params = list(model.classifier.parameters())
    optimizer = torch.optim.AdamW(
        [
            {"params": lora_params, "lr": LEARNING_RATE, "weight_decay": 0.01},
            {"params": head_params, "lr": HEAD_LR, "weight_decay": 0.01},
        ]
    )
    total_steps = max(len(train_loader) * EPOCHS, 1)
    scheduler = get_cosine_schedule_with_warmup(optimizer, int(0.1 * total_steps), total_steps)
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")
    criterion = nn.CrossEntropyLoss()

    best_mcc = -2.0
    best_epoch = 0
    history: list[dict] = []

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    for epoch in range(1, EPOCHS + 1):
        model.train()
        running_loss = 0.0
        for step, batch in enumerate(train_loader, start=1):
            ids = batch["input_ids"].to(device)
            mask = batch["attention_mask"].to(device)
            labels = batch["label"].to(device)

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", enabled=device.type == "cuda", dtype=torch.float16):
                logits = model(ids, mask)
                loss = criterion(logits, labels)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(lora_params + head_params, 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            running_loss += float(loss.item())

        val_metrics = evaluate(model, val_loader, device)
        row = {
            "epoch": epoch,
            "train_loss": round(running_loss / max(len(train_loader), 1), 5),
            "val": asdict(val_metrics),
        }
        history.append(row)
        print(
            f"Epoch {epoch}/{EPOCHS} | train_loss={row['train_loss']:.4f} "
            f"| val_MCC={val_metrics.mcc:.4f} val_AUROC={val_metrics.auroc:.4f} "
            f"val_F1={val_metrics.f1:.4f} val_Brier={val_metrics.brier_score:.4f}"
        )

        if math.isnan(val_metrics.mcc) or val_metrics.mcc > best_mcc:
            best_mcc = val_metrics.mcc
            best_epoch = epoch
            model.encoder.save_pretrained(str(OUT_DIR / "adapter"))
            torch.save(model.classifier.state_dict(), OUT_DIR / "classification_head.pt")

    # Reload best checkpoint and evaluate on held-out test split
    del model, peft_encoder, base_encoder
    if device.type == "cuda":
        torch.cuda.empty_cache()

    from peft import PeftModel

    reloaded_base = AutoModel.from_pretrained(str(model_dir), trust_remote_code=True)
    reloaded_enc = PeftModel.from_pretrained(reloaded_base, str(OUT_DIR / "adapter"))
    best_model = DnaClassifier(reloaded_enc, hidden_size=hidden_size, num_labels=2).to(device)
    best_model.classifier.load_state_dict(torch.load(OUT_DIR / "classification_head.pt", map_location=device, weights_only=True))
    test_metrics = evaluate(best_model, test_loader, device)
    print(
        f"\nTEST (best epoch {best_epoch}) | MCC={test_metrics.mcc:.4f} "
        f"AUROC={test_metrics.auroc:.4f} AUPRC={test_metrics.auprc:.4f} "
        f"F1={test_metrics.f1:.4f} Acc={test_metrics.accuracy:.4f} Brier={test_metrics.brier_score:.4f}"
    )

    report = {
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "adapter_type": "lora_seq_classifier_mean_pool",
        "dataset_id": DATASET_ID,
        "task_name": TASK_NAME,
        "split_signature": split_sig,
        "seed": SEED,
        "hidden_size": hidden_size,
        "lora_target_modules": target_modules,
        "lora_r": LORA_R,
        "lora_alpha": LORA_ALPHA,
        "max_length": MAX_LENGTH,
        "epochs": EPOCHS,
        "best_epoch": best_epoch,
        "batch_size": BATCH_SIZE,
        "train_samples": len(train_rows),
        "val_samples": len(val_rows),
        "test_samples": len(test_rows),
        "test_metrics": asdict(test_metrics),
        "history": history,
        "elapsed_seconds": round(time.time() - start_time, 1),
        "label_map": {"0": "non_promoter", "1": "promoter"},
        "scientific_notice": "Research benchmark signal only; not a clinical diagnostic model.",
    }
    (OUT_DIR / "eval_metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Package for 1-click download from Kaggle Output panel
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    shutil.make_archive(str(ZIP_PATH.with_suffix("")), "zip", root_dir=str(OUT_DIR))
    size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(f"\nDONE! Download this file from Kaggle Output:\n  {ZIP_PATH} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
