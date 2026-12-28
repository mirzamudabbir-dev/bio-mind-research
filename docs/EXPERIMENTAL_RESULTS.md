# BioMind — Experimental Results (Paper & Documentation Draft)

> **Scientific Integrity Notice:** Every number below is measured directly from saved benchmark artifacts in `docs/benchmarks/`. Rows marked **`PENDING`** have **not** yet been run and must **never** be filled with estimated or guessed numbers. BioMind is a **research-support platform**, not a clinical diagnostic tool.

---

## 1. Experimental Setup & Reproducibility

- **Genomic Classification Benchmark:** `InstaDeepAI/nucleotide_transformer_downstream_tasks_revised`, task `promoter_all` (derived from the DeePromoter benchmark; 300 bp DNA sequences, binary label: `1 = promoter` [TATA + non-TATA], `0 = non-promoter`).
- **Exact Data Split (shared across all DNA models):**
  - Train: **27,000** sequences (90% stratified holdout of original 30,000 train split, `seed = 42`)
  - Validation: **3,000** sequences (10% stratified holdout, used solely for checkpoint selection)
  - Held-out Test: **1,584** unseen sequences (evaluated once on best validation-MCC checkpoint)
  - Verification hash: **`split_signature = b140cd4e83db05a7`**
- **Pinned Model Revisions:**
  - `zhihan1996/DNABERT-2-117M` @ `7bce263b15377fc15361f52cfab88f8b586abda0` (768-dim)
  - `InstaDeepAI/nucleotide-transformer-v2-500m-multi-species` @ `06615c1660c892fc199840c18123f8385b3542a8` (1024-dim)
  - `Qwen/Qwen3-4B` @ `1cfa9a7208912126459214e8b04321603b3df60c` (production LLM)
  - `Qwen/Qwen3-0.6B` @ `c1899de289a04d12100db370d81485cdf75e47ca` (baseline LLM)
  - `BAAI/bge-small-en-v1.5` @ `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` (384-dim text)
  - `BAAI/bge-reranker-base` @ `2cfc18c9415c912f9d8155881c133215df768a70` (cross-encoder)
- **Embedding Separation:** 384-dim text, 768-dim DNABERT-2, and 1024-dim NT-v2-500M vectors are stored and evaluated separately (never compared via cosine similarity across models).
- **AlphaGenome Compliance:** Zero AlphaGenome outputs are used in any training or fine-tuning dataset (free API terms restrict use to non-commercial research inference only).
- **Training Hardware:** Kaggle free-tier NVIDIA Tesla T4 (16 GB VRAM), mixed precision FP16 (`DNABERT-2`: `1,177.1 s` / `19.6 min`).
- **Artifacts:**
  - `docs/benchmarks/dnabert2_lora_promoter_all.json`
  - `docs/benchmarks/rag_eval_baseline.json`
  - `docs/benchmarks/modal_t4_baseline.json`

---

## 2. Genomic Classification: Fine-Tuned vs. Non-Fine-Tuned Models (`promoter_all`, n = 1,584)

> To produce the two **non-fine-tuned** baseline rows fairly on the exact same `b140cd4e83db05a7` split, run [`experiments/kaggle/eval_dna_baselines.py`](../experiments/kaggle/eval_dna_baselines.py) on Kaggle (~3–6 min for DNABERT-2; set `BIOMIND_EVAL_NT=1` to include NT-v2-500M).

| Model | Configuration | Trainable Params | MCC | AUROC | AUPRC | F1 | Accuracy | Brier (↓) | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `DNABERT-2-117M` | Untrained random head (frozen) | 0% | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | Run `eval_dna_baselines.py` |
| `DNABERT-2-117M` | Frozen embeddings + Linear Probe | Head only | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | Run `eval_dna_baselines.py` |
| **`DNABERT-2-117M`** | **LoRA fine-tuned (`r=16, α=32`, `Wqkv`/`wo`)** | **1.12% (1.33M / 118.4M)** | **0.7633** | **0.9562** | **0.9590** | **0.8787** | **88.13%** | **0.0824** | **Measured (best epoch 2/5)** |
| `NT-v2-500M` | Frozen embeddings + Linear Probe | Head only | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | Run `eval_dna_baselines.py` |
| `NT-v2-500M` | LoRA fine-tuned (`r=16, α=32`) | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | Training on Kaggle |

### DNABERT-2-117M Validation Learning Curve (Checkpoint Selection Evidence)

| Epoch | Train Loss | Val Loss | Val MCC | Val AUROC | Val AUPRC | Val F1 | Val Acc | Val Brier (↓) | Selected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 0.3582 | 0.2771 | 0.7622 | 0.9515 | 0.9586 | 0.8800 | 88.10% | 0.0857 | — |
| **2** | **0.2610** | **0.2684** | **0.7838** | **0.9548** | **0.9617** | **0.8831** | **88.93%** | **0.0828** | **Best (`val_MCC`)** |
| 3 | 0.2277 | 0.2855 | 0.7692 | 0.9539 | 0.9609 | 0.8753 | 88.20% | 0.0866 | Overfit start |
| 4 | 0.1959 | 0.2844 | 0.7702 | 0.9525 | 0.9598 | 0.8790 | 88.37% | 0.0861 | — |
| 5 | 0.1786 | 0.3085 | 0.7687 | 0.9521 | 0.9594 | 0.8794 | 88.33% | 0.0891 | — |

**Key Finding:** Training loss decreased monotonically across all 5 epochs (`0.3582 → 0.1786`), whereas validation loss bottomed at **Epoch 2 (`0.2684`)** before rising to **`0.3085`** at Epoch 5. Selecting the checkpoint by `val_MCC` prevented overfitting and yielded a compact **4.70 MB** LoRA adapter (`adapter_model.safetensors`: 5.1 MB + `classification_head.pt`: 8 KB) — **~100× smaller** than storing a full fine-tuned model checkpoint.

---

## 3. Hybrid RAG Retrieval & Cross-Encoder Reranking (n = 16 In-Corpus + 2 Out-of-Corpus)

Measured live against Supabase PostgreSQL (`pgvector` + FTS + Python RRF) across `paper1.pdf`, `paper2.pdf`, `paper3.pdf`, and `Genomic_Data_101.pdf` (`docs/benchmarks/rag_eval_baseline.json`):

| Retrieval Pipeline | Recall@5 | MRR | nDCG@5 | Citation Correctness | Out-of-Corpus Flagged (`< 0.0`) | Avg Latency |
| --- | --- | --- | --- | --- | --- | --- |
| Hybrid RRF only (`BGE-small` + Postgres FTS) | 1.0000 | 0.9062 | 0.9308 | 1.0000 | N/A (no rerank score) | 2,728 ms |
| **Hybrid RRF + `BGE-reranker-base`** | **1.0000** | **0.9375** | **0.9539** | **1.0000** | **2 / 2 (`-8.73`, `-9.46`)** | 6,963 ms |
| **Delta (Reranker − RRF only)** | `0.0000` | **`+0.0313`** | **`+0.0231`** | `0.0000` | Enables abstention | `+4,235 ms` |

- **Live `Qwen3-0.6B` Baseline Bracket Citation Check (3 queries):** `1.0000` citation grounding correctness (`0` fabricated `[n]` IDs across 6 total inline citations). *Qualitative caveat noted:* one answer briefly mischaracterized Maxam–Gilbert sequencing as "more cost-effective than Sanger," illustrating why citation ID presence alone does not guarantee factual entailment — motivating stronger LLM evaluation (`Qwen3-4B` vs. QLoRA).

---

## 4. Language Model Grounding Comparison (`Qwen3-4B` Base vs. QLoRA)

| Model | Citation Accuracy | Conflict Neutrality | Uncertainty Reporting | Safe Vector Handling | Overall | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `Qwen/Qwen3-4B` (Base) | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | Run `train_qwen4b_lora.py` |
| `Qwen/Qwen3-4B` (4-bit QLoRA) | *PENDING* | *PENDING* | *PENDING* | *PENDING* | *PENDING* | Run `train_qwen4b_lora.py` |

*(Note: The current built-in SFT set in `train_qwen4b_lora.py` has 16 train / 4 eval proof-of-concept cases. For thesis-grade statistical significance, expand via `BIOMIND_SFT_JSONL` using verified non-AlphaGenome records before final reporting.)*

---

## 5. Cloud Architecture Latency & Credit Efficiency (Modal Scale-to-Zero Baseline)

Captured live against `biomind-edge-gateway` + Modal (`docs/benchmarks/modal_t4_baseline.json`, **0 Redis, 0 Celery**):

| Metric | Measured Value |
| --- | --- |
| Cloudflare Worker `/health` latency | `260.7 ms` (HTTP 200) |
| Modal FastAPI `/ready` (first / warm) | `1,650.3 ms` / `1,729.0 ms` (HTTP 200) |
| Job sample failure / DLQ rate | **`0.0%`** (6 completed, 0 failed) |
| Avg queue pickup delay (T4 baseline) | `7.19 s` |
| Avg end-to-end execution (T4 baseline) | `36.73 s` (max `56.15 s`) |
| Estimated cost per T4 job (incl. 30 s scaledown) | `~$0.0115` (~**2,583 jobs** per `$30` monthly credit) |

*Deployment observation (2026-12-28):* Switching inference from `T4` to `L4` later surfaced occasional L4 scheduling backlogs (`num_total_runners=0`). Two mitigations were deployed: (1) routing `literature_ingest` jobs to a dedicated scale-to-zero **CPU** worker (`ingest_literature_remote`), and (2) adding **`gpu=["L4", "A10G"]`** fallback on `run_gpu_worker_drain`, which immediately cleared the backlog.

---

## 6. Ready-to-Paste Paper Paragraph (Base Paper / Final Report)

> We evaluated parameter-efficient fine-tuning (LoRA, $r=16$, $\alpha=32$) on the standardized `promoter_all` binary promoter-classification benchmark (`InstaDeepAI/nucleotide_transformer_downstream_tasks_revised`; 27,000 train, 3,000 validation, and 1,584 held-out test sequences, split signature `b140cd4e83db05a7`). Fine-tuning only **1.12%** of `DNABERT-2-117M` parameters (1.33M of 118.4M) in its attention projection layers (`Wqkv`, `wo`) with attention-masked mean pooling achieved a test **MCC of 0.7633**, **AUROC of 0.9562**, **AUPRC of 0.9590**, **F1 of 0.8787**, **accuracy of 88.13%**, and **Brier score of 0.0824**, peaking at Epoch 2 before validation loss increased under continued training (0.2684 → 0.3085). In the literature retrieval subsystem, combining dense (`BGE-small-en-v1.5`) and sparse (PostgreSQL full-text search) retrieval via Reciprocal Rank Fusion achieved perfect `Recall@5 = 1.0000` (`MRR = 0.9062`, `nDCG@5 = 0.9308`), while adding `BGE-reranker-base` cross-encoder reranking improved ranking quality to **`MRR = 0.9375` (+0.0313)** and **`nDCG@5 = 0.9539` (+0.0231)** and flagged 2/2 out-of-corpus distractor queries with strongly negative scores (`−8.73`, `−9.46`). These results demonstrate that modular, source-attributed retrieval and compact LoRA adaptation can achieve strong genomic and literature performance without costly full-parameter retraining or in-memory brokers such as Redis or Celery. *(Direct comparison rows against frozen linear-probe baselines, `NT-v2-500M`, and `Qwen3-4B` QLoRA will be added upon completion of the corresponding runs.)*

### LaTeX Table Snippet (Drop-In for IEEE / ACM / Thesis)

```latex
\begin{table}[t]
\centering
\caption{Genomic Promoter Classification (\texttt{promoter\_all}, $n=1{,}584$, split \texttt{b140cd4e83db05a7}).}
\label{tab:dna-results}
\begin{tabular}{llccccc}
\hline
\textbf{Model} & \textbf{Setting} & \textbf{MCC} & \textbf{AUROC} & \textbf{AUPRC} & \textbf{F1} & \textbf{Brier $\downarrow$} \\
\hline
DNABERT-2-117M & Frozen + Linear Probe & -- & -- & -- & -- & -- \\
DNABERT-2-117M & LoRA ($r=16$, 1.12\%) & \textbf{0.7633} & \textbf{0.9562} & \textbf{0.9590} & \textbf{0.8787} & \textbf{0.0824} \\
NT-v2-500M     & Frozen + Linear Probe & -- & -- & -- & -- & -- \\
NT-v2-500M     & LoRA ($r=16$)         & -- & -- & -- & -- & -- \\
\hline
\end{tabular}
\end{table}
```

---

## 7. Current Integration Status (Important Honesty Note)

- The fine-tuned `DNABERT-2-117M` LoRA adapter (`4.70 MB`) is **validated and stored locally** at `data/adapters/dnabert2_lora_adapter/`, and its metrics are archived at `docs/benchmarks/dnabert2_lora_promoter_all.json`.
- It is **not yet active in production inference** on Modal (`DnaBert2Encoder` currently runs the base `zhihan1996/DNABERT-2-117M` weights). Once `NT-v2-500M` finishes on Kaggle, both adapters will be uploaded together to Modal Volume `biomind-model-cache/adapters/` with optional PEFT loading.
