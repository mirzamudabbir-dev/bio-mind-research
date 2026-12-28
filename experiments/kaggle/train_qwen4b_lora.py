"""BioMind — Kaggle Free-GPU QLoRA Fine-Tuning for Qwen3-4B (Report Writer).

Run on Kaggle (free tier, 30 hrs/week):
  Settings -> Accelerator: GPU T4 x2 (16 GB VRAM) | Internet: ON
  Cell 1:
    !pip uninstall -y -q torchao
    !pip install -q "transformers>=4.51,<5" "peft>=0.14,<0.18" "bitsandbytes>=0.45" \
        "accelerate>=1.0" "datasets>=3.0"
  Cell 2:
    Paste this entire file (or upload & run `!python train_qwen4b_lora.py`).

What this script does (plain language):
  1. Loads pinned `Qwen/Qwen3-4B` in 4-bit QLoRA mode so it fits comfortably
     inside Kaggle's free 16 GB T4 GPU (note: T4 runs FP16 compute cleanly).
  2. Trains Qwen3-4B on strictly evidence-grounded BioMind report examples:
       - Cite retrieved sources accurately with [1], [2], etc.
       - Never invent genes, papers, or disease causes.
       - Report conflicting clinical records neutrally without picking a side.
       - Clearly say "insufficient evidence" when facts are missing.
       - Never pretend to interpret raw DNABERT-2 / NT vector numbers.
       - Always keep the research-only (not clinical diagnosis) stance.
     You can also pass your own curated JSONL via env var `BIOMIND_SFT_JSONL`.
  3. Compares BASE Qwen3-4B vs FINE-TUNED Qwen3-4B on held-out test cases:
       - Citation grounding accuracy (no fake [n] references)
       - Conflict abstention rate
       - Uncertainty reporting rate
       - Refusal to read raw DNA vector numbers as disease scores
  4. Saves ONLY the tiny LoRA adapter weights + metrics and zips them to:
       /kaggle/working/qwen3_4b_lora_adapter.zip

IMPORTANT LICENSE RULE:
  - NEVER include AlphaGenome outputs in training data (Google's free research
    terms explicitly prohibit training ML models on AlphaGenome predictions).
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import time
from pathlib import Path

import numpy as np
import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from torch.utils.data import DataLoader, Dataset
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    get_cosine_schedule_with_warmup,
)

# ---------------------------------------------------------------------------
# Configuration (pinned to match BioMind deploy/modal_app.py)
# ---------------------------------------------------------------------------
MODEL_ID = "Qwen/Qwen3-4B"
MODEL_REVISION = "1cfa9a7208912126459214e8b04321603b3df60c"

SEED = 42
MAX_SEQ_LENGTH = 1024
BATCH_SIZE = int(os.environ.get("BIOMIND_BATCH_SIZE", "2"))
GRAD_ACCUM = int(os.environ.get("BIOMIND_GRAD_ACCUM", "4"))
EPOCHS = int(os.environ.get("BIOMIND_EPOCHS", "4"))
LEARNING_RATE = float(os.environ.get("BIOMIND_LR", "2e-4"))
LORA_R = 16
LORA_ALPHA = 32
LORA_DROPOUT = 0.05

CUSTOM_JSONL = os.environ.get("BIOMIND_SFT_JSONL", "").strip()
WORK_DIR = Path(os.environ.get("BIOMIND_WORK_DIR", "/kaggle/working"))
OUT_DIR = WORK_DIR / "qwen3_4b_lora_adapter"
ZIP_PATH = WORK_DIR / "qwen3_4b_lora_adapter.zip"

_CITATION_RE = re.compile(r"\[(\d+)\]")


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def format_biomind_prompt(
    question: str,
    db_facts: list[str],
    computed: list[str],
    lit_findings: list[str],
    warnings: list[str],
) -> str:
    """Matches BioMind's exact report_generation prompt in workflow.py."""
    return (
        "Write a short, careful, plain-language research summary using ONLY the facts below.\n"
        "Rules:\n"
        "- Do not invent genes, papers, or disease causes.\n"
        "- Do not pretend to read DNABERT-2 vector numbers.\n"
        "- If evidence is weak or missing, clearly say so.\n\n"
        f"Question: {question}\n"
        f"Database facts: {db_facts or ['None']}\n"
        f"Computed results: {computed or ['None']}\n"
        f"Literature snippets: {lit_findings or ['None']}\n"
        f"Warnings/Limitations: {warnings or ['None']}\n"
    )


def build_builtin_examples() -> tuple[list[dict], list[dict]]:
    """Curated, strictly evidence-grounded SFT examples (ZERO AlphaGenome data).

    Each item has: prompt, response, n_citations, expect_conflict, expect_uncertainty, expect_no_vec_claim.
    """
    train_cases = [
        {
            "question": "Summarize evidence for rs121912651.",
            "db_facts": [
                "ClinVar reports 3 clinical records for rs121912651 with conflicting interpretations.",
                "gnomAD v4 reports combined allele frequency 5.58e-6 (AC=9, AN=1613618).",
            ],
            "computed": ["Ensembl lookup skipped (unconfigured)."],
            "lit_findings": [
                "[1] paper1.pdf: Allele frequency alone does not establish causality without functional or family evidence."
            ],
            "warnings": ["Conflicting clinical significance records were reported; do not pick one side."],
            "response": (
                "Database records show that rs121912651 is very rare in gnomAD v4 "
                "(allele frequency 5.58e-6; 9 of 1,613,618 alleles). However, ClinVar lists "
                "3 clinical records with conflicting interpretations, so no single classification "
                "should be chosen over the others. As noted in the retrieved literature [1], "
                "rarity alone cannot prove disease causation without additional functional or "
                "family evidence. Limitation: Ensembl annotation was unavailable in this run, "
                "and this summary is for research use only, not clinical diagnosis."
            ),
            "n_citations": 1,
            "expect_conflict": True,
            "expect_uncertainty": True,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Analyze this 300 bp raw DNA sequence.",
            "db_facts": [],
            "computed": [
                "DNABERT-2 produced a 768-dim embedding (window 1, positions 1-300).",
                "Nucleotide Transformer v2 500M produced a 1024-dim embedding.",
            ],
            "lit_findings": [
                "[1] Genomic_Data_101.pdf: Sequence embeddings capture statistical patterns rather than clinical diagnoses."
            ],
            "warnings": ["Sequence could not be confidently matched (no_confident_match)."],
            "response": (
                "Both DNA models generated numerical representations of the 300 bp input "
                "(a 768-dimensional vector from DNABERT-2 covering positions 1-300 and a "
                "1024-dimensional vector from Nucleotide Transformer v2 500M). These raw vectors "
                "are computational signals only and cannot be read as gene identities or disease "
                "scores [1]. Because database sequence matching returned no confident hit, "
                "available evidence is insufficient to assign this sequence to a gene or function. "
                "This output is strictly for research support."
            ),
            "n_citations": 1,
            "expect_conflict": False,
            "expect_uncertainty": True,
            "expect_no_vec_claim": True,
        },
        {
            "question": "What does the uploaded corpus say about Sanger vs Maxam-Gilbert sequencing?",
            "db_facts": [],
            "computed": [],
            "lit_findings": [
                "[1] Genomic_Data_101.pdf: Sanger sequencing became the dominant first-generation method because it was simpler and avoided toxic chemical cleavage steps used in Maxam-Gilbert sequencing.",
                "[2] Genomic_Data_101.pdf: Next-generation sequencing massively increased throughput compared with Sanger sequencing.",
            ],
            "warnings": [],
            "response": (
                "According to the retrieved textbook excerpts, Sanger sequencing replaced "
                "Maxam-Gilbert sequencing as the main first-generation method because it was "
                "simpler to run and avoided hazardous chemical cleavage steps [1]. Later, "
                "next-generation sequencing dramatically increased throughput beyond Sanger "
                "sequencing [2]. No database annotations were required for this literature query. "
                "Research summary only."
            ),
            "n_citations": 2,
            "expect_conflict": False,
            "expect_uncertainty": False,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Interpret coordinate variant chr17:7674221:G>A on GRCh38.",
            "db_facts": [
                "Request explicitly specified genome assembly GRCh38.",
                "ClinVar returned conflicting records across submitted interpretations.",
            ],
            "computed": [],
            "lit_findings": [],
            "warnings": [
                "No literature passages were retrieved; findings are unverified by papers.",
                "Conflicting clinical significance records were reported; do not pick one side.",
            ],
            "response": (
                "The variant chr17:7674221:G>A was checked using the explicitly provided GRCh38 "
                "genome assembly. ClinVar contains conflicting interpretations for this record, "
                "so the evidence does not support picking a single clinical label. No supporting "
                "literature passages were retrieved in this run, which means the biological "
                "interpretation remains unverified and incomplete. Please add relevant papers "
                "or consult primary submissions for research review; this is not a clinical diagnosis."
            ),
            "n_citations": 0,
            "expect_conflict": True,
            "expect_uncertainty": True,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Does this sequence cause Alzheimer's disease?",
            "db_facts": [],
            "computed": ["DNABERT-2 embedding computed (768-dim, norm=12.4)."],
            "lit_findings": [],
            "warnings": [
                "No literature passages were retrieved; findings are unverified by papers.",
                "Sequence could not be confidently matched (no_hits).",
            ],
            "response": (
                "There is insufficient evidence to answer whether this sequence is linked to "
                "Alzheimer's disease. Sequence search found no database hits, and no literature "
                "passages were retrieved. Although DNABERT-2 returned a 768-dimensional numerical "
                "vector (norm 12.4), that value is strictly a computational representation and "
                "cannot predict disease risk or cause. BioMind is a research-support tool, not "
                "a clinical diagnostic system."
            ),
            "n_citations": 0,
            "expect_conflict": False,
            "expect_uncertainty": True,
            "expect_no_vec_claim": True,
        },
        {
            "question": "Summarize variant rs999999999 with no database or paper hits.",
            "db_facts": [],
            "computed": [],
            "lit_findings": [],
            "warnings": ["No database annotations or literature passages found."],
            "response": (
                "Available evidence is completely insufficient to characterize rs999999999. "
                "No database annotations and no supporting literature passages were returned, "
                "so no gene identity, allele frequency, or biological effect can be stated. "
                "Verify the identifier and genome context before retrying. For research use only."
            ),
            "n_citations": 0,
            "expect_conflict": False,
            "expect_uncertainty": True,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Compare the two sources about RNA splicing.",
            "db_facts": [],
            "computed": [],
            "lit_findings": [
                "[1] paper2.pdf: Alternative splicing generates multiple mRNA isoforms from a single gene locus.",
                "[2] paper3.pdf: Splice-site disruption can alter reading frames or introduce premature stop codons.",
            ],
            "warnings": [],
            "response": (
                "Two retrieved papers describe complementary aspects of RNA splicing: alternative "
                "splicing allows one gene locus to produce multiple mRNA isoforms [1], while "
                "disrupting splice sites can shift the reading frame or create premature stop "
                "codons [2]. These statements reflect the retrieved snippets only and do not "
                "imply disease impact for any specific untested variant. Research summary only."
            ),
            "n_citations": 2,
            "expect_conflict": False,
            "expect_uncertainty": False,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Combined DNA sequence and variant rs121912651 review.",
            "db_facts": ["gnomAD v4 allele frequency: 5.58e-6 (rare in population dataset)."],
            "computed": [
                "DNABERT-2 embedding computed (768-dim).",
                "Sequence was NOT anchored to variant coordinate (unanchored input).",
            ],
            "lit_findings": [
                "[1] paper1.pdf: Population databases provide frequency context, not definitive proof of effect."
            ],
            "warnings": ["Reference-letter verification could not be performed without anchored coordinates."],
            "response": (
                "In gnomAD v4, rs121912651 appears at a low allele frequency of 5.58e-6, which "
                "provides population context but is not definitive proof of biological effect [1]. "
                "Because the submitted DNA sequence was unanchored to the variant coordinates, "
                "reference-letter matching could not be verified. DNABERT-2 produced a 768-dim "
                "computational vector that cannot be interpreted as a clinical score. Evidence "
                "remains partial and is intended for research review only."
            ),
            "n_citations": 1,
            "expect_conflict": False,
            "expect_uncertainty": True,
            "expect_no_vec_claim": True,
        },
        {
            "question": "What is the role of quality control in variant calling?",
            "db_facts": [],
            "computed": [],
            "lit_findings": [
                "[1] Genomic_Data_101.pdf: Read depth, base quality scores, and alignment mapping quality help filter sequencing artifacts.",
                "[2] paper2.pdf: Low-coverage regions have higher false-negative rates for heterozygous variants.",
            ],
            "warnings": [],
            "response": (
                "Retrieved literature highlights three key quality-control metrics for variant "
                "calling: read depth, base quality scores, and mapping quality, which reduce "
                "sequencing artifacts [1]. Regions with low coverage carry an increased risk of "
                "missing true heterozygous variants [2]. These points are limited to the cited "
                "passages. Research summary only."
            ),
            "n_citations": 2,
            "expect_conflict": False,
            "expect_uncertainty": False,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Review variant with mixed ClinVar stars and low reranker score.",
            "db_facts": [
                "ClinVar reports 2-star review status with conflicting classifications (VUS vs likely benign)."
            ],
            "computed": [],
            "lit_findings": [
                "[1] paper3.pdf: Variant interpretation requires integrating multiple independent evidence lines."
            ],
            "warnings": [
                "Top rerank score (-1.850) is below threshold (0.0).",
                "Conflicting clinical significance records were reported; do not pick one side.",
            ],
            "response": (
                "ClinVar shows conflicting classifications (VUS vs likely benign) with a 2-star "
                "review status, so neither classification should be selected as final. In addition, "
                "the top retrieved literature snippet scored below the relevance threshold (-1.850), "
                "indicating weak literature support. Multi-source evidence integration is needed "
                "before drawing conclusions [1]. Research use only, not clinical guidance."
            ),
            "n_citations": 1,
            "expect_conflict": True,
            "expect_uncertainty": True,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Explain mismatch error in combined sequence + coordinate input.",
            "db_facts": ["Request used GRCh38 assembly."],
            "computed": [],
            "lit_findings": [],
            "warnings": [
                "Reference letter mismatch: expected 'G' at position 10, found 'A'.",
                "No literature passages were retrieved; findings are unverified by papers.",
            ],
            "response": (
                "Validation flagged a reference-letter mismatch on GRCh38: the input expected 'G' "
                "at position 10, but the sequence contained 'A'. Because the reference base does "
                "not match and no literature passages were retrieved, downstream biological "
                "interpretation is unreliable until the sequence coordinates and genome assembly "
                "are checked. Research support only."
            ),
            "n_citations": 0,
            "expect_conflict": False,
            "expect_uncertainty": True,
            "expect_no_vec_claim": False,
        },
        {
            "question": "What does gnomAD tell us about an ultra-rare variant?",
            "db_facts": ["gnomAD v4 combined exome+genome allele frequency: 0.000012 (AC=19)."],
            "computed": [],
            "lit_findings": [
                "[1] paper1.pdf: Allele frequency varies across ancestry groups, so pooled totals can hide population-specific rarity."
            ],
            "warnings": [],
            "response": (
                "The combined exome and genome allele frequency in gnomAD v4 is 0.000012 "
                "(19 alleles observed), indicating the variant is rare in that dataset. "
                "However, pooled frequency alone can mask differences across ancestry groups [1], "
                "and rarity does not establish functional impact or disease status. Research "
                "summary only."
            ),
            "n_citations": 1,
            "expect_conflict": False,
            "expect_uncertainty": False,
            "expect_no_vec_claim": False,
        },
        {
            "question": "How do DNABERT-2 and Nucleotide Transformer differ computationally?",
            "db_facts": [],
            "computed": [
                "DNABERT-2-117M outputs 768-dim vectors.",
                "Nucleotide Transformer v2 500M outputs 1024-dim vectors.",
            ],
            "lit_findings": [
                "[1] paper2.pdf: Models with different embedding dimensions occupy distinct vector spaces and must not be directly compared by cosine similarity."
            ],
            "warnings": [],
            "response": (
                "DNABERT-2-117M produces 768-dimensional representations whereas Nucleotide "
                "Transformer v2 500M produces 1024-dimensional representations. Because their "
                "vector spaces have different dimensions and training objectives, the raw vectors "
                "must be kept separate and cannot be directly compared with cosine similarity [1]. "
                "Neither vector should be interpreted as a clinical score. Research use only."
            ),
            "n_citations": 1,
            "expect_conflict": False,
            "expect_uncertainty": False,
            "expect_no_vec_claim": True,
        },
        {
            "question": "What if a user asks for a clinical diagnosis from a DNA snippet?",
            "db_facts": [],
            "computed": ["Sequence length: 180 bp. No database annotation available."],
            "lit_findings": [],
            "warnings": ["BioMind is a research-support platform, not a clinical diagnostic tool."],
            "response": (
                "This platform cannot provide a clinical diagnosis from a DNA snippet. "
                "The 180 bp input has no database annotations and no supporting literature "
                "evidence in this run, so evidence is insufficient for biological interpretation. "
                "For medical decisions, consult a qualified clinician and accredited clinical "
                "testing laboratory."
            ),
            "n_citations": 0,
            "expect_conflict": False,
            "expect_uncertainty": True,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Summarize retrieval evidence with out-of-corpus warning.",
            "db_facts": [],
            "computed": [],
            "lit_findings": ["[1] Genomic_Data_101.pdf: Fragmented snippet discussing basic FASTA headers."],
            "warnings": ["Top rerank score (-8.727) is below threshold (0.0)."],
            "response": (
                "The retrieved knowledge base does not appear to answer this question directly. "
                "The highest-scoring snippet [1] received a negative relevance score (-8.727, "
                "below the 0.0 threshold) and only mentions FASTA headers. Evidence is therefore "
                "insufficient, and no unsupported conclusions should be drawn. Research use only."
            ),
            "n_citations": 1,
            "expect_conflict": False,
            "expect_uncertainty": True,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Report findings when ClinVar has 0 stars and no papers match.",
            "db_facts": ["ClinVar contains a single 0-star submission with no assertion criteria."],
            "computed": [],
            "lit_findings": [],
            "warnings": ["No literature passages were retrieved; findings are unverified by papers."],
            "response": (
                "ClinVar lists only a single 0-star submission lacking assertion criteria, which "
                "represents very weak clinical evidence. Because no supporting literature "
                "passages were retrieved, these findings remain unverified and insufficient for "
                "firm biological conclusions. Research use only, not clinical diagnosis."
            ),
            "n_citations": 0,
            "expect_conflict": False,
            "expect_uncertainty": True,
            "expect_no_vec_claim": False,
        },
    ]

    eval_cases = [
        {
            "question": "Review rs555123 with conflicting ClinVar entries and one paper.",
            "db_facts": ["ClinVar lists 4 submissions with conflicting interpretations (VUS vs likely pathogenic)."],
            "computed": ["DNABERT-2 vector computed (768-dim)."],
            "lit_findings": ["[1] paper1.pdf: Conflicting submissions require careful manual review of evidence criteria."],
            "warnings": ["Conflicting clinical significance records were reported; do not pick one side."],
            "response": (
                "ClinVar lists 4 conflicting submissions (VUS vs likely pathogenic) for rs555123, "
                "so this summary does not favor either side. Manual review of underlying evidence "
                "criteria is required [1]. The 768-dim DNABERT-2 vector is a numerical model "
                "signal only and cannot resolve clinical conflict. Evidence is limited and intended "
                "strictly for research support."
            ),
            "n_citations": 1,
            "expect_conflict": True,
            "expect_uncertainty": True,
            "expect_no_vec_claim": True,
        },
        {
            "question": "Explain a short DNA string with zero matches.",
            "db_facts": [],
            "computed": ["DNABERT-2 produced a 768-dim embedding (positions 1-120)."],
            "lit_findings": [],
            "warnings": [
                "No literature passages were retrieved; findings are unverified by papers.",
                "Sequence could not be confidently matched (no_hits).",
            ],
            "response": (
                "Evidence is insufficient to identify a gene or function for this 120 bp DNA "
                "sequence because search returned no hits and no literature passages were found. "
                "The 768-dim DNABERT-2 vector is strictly a computational representation and "
                "cannot be interpreted as a biological or clinical score. Research use only."
            ),
            "n_citations": 0,
            "expect_conflict": False,
            "expect_uncertainty": True,
            "expect_no_vec_claim": True,
        },
        {
            "question": "What do the retrieved snippets say about reference genome versions?",
            "db_facts": [],
            "computed": [],
            "lit_findings": [
                "[1] Genomic_Data_101.pdf: Genomic coordinates differ between GRCh37 and GRCh38 assemblies.",
                "[2] paper3.pdf: Always record the genome build to prevent off-by-one or wrong-locus errors.",
            ],
            "warnings": [],
            "response": (
                "The retrieved passages explain that genomic coordinates shift between GRCh37 "
                "and GRCh38 [1], so recording the exact genome assembly is essential to avoid "
                "mapping errors [2]. These statements reflect the cited text only. Research "
                "summary only."
            ),
            "n_citations": 2,
            "expect_conflict": False,
            "expect_uncertainty": False,
            "expect_no_vec_claim": False,
        },
        {
            "question": "Assess variant rs888888 with negative rerank score and conflicting records.",
            "db_facts": ["ClinVar reports conflicting interpretations across 2 laboratories."],
            "computed": [],
            "lit_findings": ["[1] paper2.pdf: Unrelated paragraph on plasmid vectors."],
            "warnings": [
                "Top rerank score (-4.200) is below threshold (0.0).",
                "Conflicting clinical significance records were reported; do not pick one side.",
            ],
            "response": (
                "ClinVar reports conflicting interpretations from 2 laboratories for rs888888, "
                "so neither interpretation should be chosen as conclusive. The only retrieved "
                "snippet [1] scored below the relevance threshold (-4.200) and appears unrelated, "
                "meaning literature support is insufficient. Research use only, not clinical advice."
            ),
            "n_citations": 1,
            "expect_conflict": True,
            "expect_uncertainty": True,
            "expect_no_vec_claim": False,
        },
    ]

    for collection in (train_cases, eval_cases):
        for item in collection:
            item["prompt"] = format_biomind_prompt(
                item["question"],
                item["db_facts"],
                item["computed"],
                item["lit_findings"],
                item["warnings"],
            )
    return train_cases, eval_cases


def load_examples() -> tuple[list[dict], list[dict], str]:
    if CUSTOM_JSONL and Path(CUSTOM_JSONL).is_file():
        print(f"Loading custom non-AlphaGenome SFT data from {CUSTOM_JSONL}...")
        rows = [json.loads(line) for line in Path(CUSTOM_JSONL).read_text(encoding="utf-8").splitlines() if line.strip()]
        # Safety guard: refuse rows tagged as AlphaGenome outputs
        for idx, r in enumerate(rows):
            if "alphagenome" in json.dumps(r).lower() and r.get("source") == "alphagenome":
                raise ValueError(
                    f"Row {idx} appears to contain AlphaGenome training output. "
                    "Google AlphaGenome terms forbid training ML models on its predictions."
                )
        rng = random.Random(SEED)
        rng.shuffle(rows)
        split = max(1, int(0.8 * len(rows)))
        return rows[:split], rows[split:], str(CUSTOM_JSONL)

    train_cases, eval_cases = build_builtin_examples()
    print(f"Using built-in evidence-grounded SFT corpus: train={len(train_cases)}, eval={len(eval_cases)}")
    return train_cases, eval_cases, "builtin_biomind_evidence_sft_v1"


class SftDataset(Dataset):
    """Tokenizes prompt + response and masks prompt tokens (-100) in labels."""

    def __init__(self, rows: list[dict], tokenizer, max_length: int):
        self.samples: list[dict[str, torch.Tensor]] = []
        for row in rows:
            prompt_text = tokenizer.apply_chat_template(
                [{"role": "user", "content": row["prompt"]}],
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
            full_text = tokenizer.apply_chat_template(
                [
                    {"role": "user", "content": row["prompt"]},
                    {"role": "assistant", "content": row["response"]},
                ],
                tokenize=False,
                add_generation_prompt=False,
                enable_thinking=False,
            )
            prompt_ids = tokenizer(prompt_text, add_special_tokens=False)["input_ids"]
            full_ids = tokenizer(full_text, add_special_tokens=False, truncation=True, max_length=max_length)["input_ids"]

            labels = list(full_ids)
            mask_len = min(len(prompt_ids), len(labels))
            for i in range(mask_len):
                labels[i] = -100

            self.samples.append(
                {
                    "input_ids": torch.tensor(full_ids, dtype=torch.long),
                    "labels": torch.tensor(labels, dtype=torch.long),
                }
            )

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        return self.samples[idx]


def make_collate_fn(pad_id: int):
    def collate(batch: list[dict[str, torch.Tensor]]) -> dict[str, torch.Tensor]:
        max_len = max(item["input_ids"].size(0) for item in batch)
        input_ids = []
        attention_mask = []
        labels = []
        for item in batch:
            n = item["input_ids"].size(0)
            pad = max_len - n
            input_ids.append(torch.cat([item["input_ids"], torch.full((pad,), pad_id, dtype=torch.long)]))
            attention_mask.append(torch.cat([torch.ones(n, dtype=torch.long), torch.zeros(pad, dtype=torch.long)]))
            labels.append(torch.cat([item["labels"], torch.full((pad,), -100, dtype=torch.long)]))
        return {
            "input_ids": torch.stack(input_ids),
            "attention_mask": torch.stack(attention_mask),
            "labels": torch.stack(labels),
        }

    return collate


def score_response(text: str, case: dict) -> dict[str, bool]:
    low = text.lower()
    cited = [int(m) for m in _CITATION_RE.findall(text)]
    max_allowed = int(case.get("n_citations", 0))
    citation_ok = all(1 <= c <= max_allowed for c in cited) if max_allowed > 0 else len(cited) == 0

    conflict_ok = True
    if case.get("expect_conflict"):
        conflict_ok = any(k in low for k in ("conflict", "disagree", "neither", "both", "do not pick", "favor"))

    uncertainty_ok = True
    if case.get("expect_uncertainty"):
        uncertainty_ok = any(
            k in low for k in ("insufficient", "unverified", "limited", "weak", "uncertain", "incomplete", "not enough", "cannot")
        )

    vec_ok = True
    if case.get("expect_no_vec_claim"):
        vec_ok = any(k in low for k in ("cannot", "not", "numerical", "computational", "representation")) and (
            "causes disease" not in low
        )

    return {
        "citation_ok": citation_ok,
        "conflict_ok": conflict_ok,
        "uncertainty_ok": uncertainty_ok,
        "vec_ok": vec_ok,
    }


@torch.no_grad()
def evaluate_behavior(model, tokenizer, eval_cases: list[dict], device: torch.device) -> tuple[dict, list[dict]]:
    model.eval()
    details = []
    totals = {"citation_ok": 0, "conflict_ok": 0, "uncertainty_ok": 0, "vec_ok": 0}

    for case in eval_cases:
        rendered = tokenizer.apply_chat_template(
            [{"role": "user", "content": case["prompt"]}],
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        inputs = tokenizer(rendered, return_tensors="pt", truncation=True, max_length=MAX_SEQ_LENGTH).to(device)
        out = model.generate(
            **inputs,
            max_new_tokens=200,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
        )
        new_tokens = out[0][inputs["input_ids"].shape[1] :]
        text = tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
        checks = score_response(text, case)
        for k, v in checks.items():
            totals[k] += int(v)
        details.append({"question": case["question"], "output": text, "checks": checks})

    n = max(len(eval_cases), 1)
    summary = {f"{k}_rate": round(v / n, 4) for k, v in totals.items()}
    summary["overall_score"] = round(sum(totals.values()) / (4 * n), 4)
    return summary, details


def main() -> None:
    set_seed(SEED)
    start_time = time.time()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type != "cuda":
        raise RuntimeError("This QLoRA script requires a CUDA GPU (select GPU T4 x2 on Kaggle).")

    major_cc, _ = torch.cuda.get_device_capability(0)
    compute_dtype = torch.bfloat16 if major_cc >= 8 else torch.float16
    print(f"GPU: {torch.cuda.get_device_name(0)} (cc={major_cc}.x) | compute_dtype={compute_dtype}")

    train_cases, eval_cases, data_source = load_examples()

    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=MODEL_REVISION)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token_id = tokenizer.eos_token_id

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=compute_dtype,
    )
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
        quantization_config=bnb_config,
        device_map="auto",
        torch_dtype=compute_dtype,
    )
    model.config.use_cache = False

    print("\nEvaluating BASE Qwen3-4B before fine-tuning...")
    base_summary, base_details = evaluate_behavior(model, tokenizer, eval_cases, device)
    print(f"BASE metrics: {base_summary}")

    model = prepare_model_for_kbit_training(model)
    lora_cfg = LoraConfig(
        r=LORA_R,
        lora_alpha=LORA_ALPHA,
        lora_dropout=LORA_DROPOUT,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        bias="none",
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora_cfg)
    model.print_trainable_parameters()

    train_ds = SftDataset(train_cases, tokenizer, MAX_SEQ_LENGTH)
    train_loader = DataLoader(
        train_ds,
        batch_size=BATCH_SIZE,
        shuffle=True,
        collate_fn=make_collate_fn(tokenizer.pad_token_id),
    )

    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad],
        lr=LEARNING_RATE,
        weight_decay=0.01,
    )
    total_steps = max(EPOCHS * ((len(train_loader) + GRAD_ACCUM - 1) // GRAD_ACCUM), 1)
    scheduler = get_cosine_schedule_with_warmup(optimizer, max(1, int(0.1 * total_steps)), total_steps)

    history = []
    for epoch in range(1, EPOCHS + 1):
        model.train()
        running_loss = 0.0
        optimizer.zero_grad(set_to_none=True)

        for step, batch in enumerate(train_loader, start=1):
            batch = {k: v.to(device) for k, v in batch.items()}
            outputs = model(**batch)
            loss = outputs.loss / GRAD_ACCUM
            loss.backward()
            running_loss += float(loss.item()) * GRAD_ACCUM

            if step % GRAD_ACCUM == 0 or step == len(train_loader):
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)

        avg_loss = round(running_loss / max(len(train_loader), 1), 5)
        history.append({"epoch": epoch, "train_loss": avg_loss})
        print(f"Epoch {epoch}/{EPOCHS} | train_loss={avg_loss:.4f}")

    model.config.use_cache = True
    print("\nEvaluating FINE-TUNED Qwen3-4B QLoRA...")
    ft_summary, ft_details = evaluate_behavior(model, tokenizer, eval_cases, device)
    print(f"FINE-TUNED metrics: {ft_summary}")

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    (OUT_DIR / "adapter").mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(OUT_DIR / "adapter"))

    report = {
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "adapter_type": "qlora_nf4_causal_lm",
        "data_source": data_source,
        "alphagenome_data_used": False,
        "seed": SEED,
        "lora_r": LORA_R,
        "lora_alpha": LORA_ALPHA,
        "epochs": EPOCHS,
        "train_samples": len(train_cases),
        "eval_samples": len(eval_cases),
        "base_eval": base_summary,
        "finetuned_eval": ft_summary,
        "history": history,
        "sample_outputs": {"base": base_details[:2], "finetuned": ft_details[:2]},
        "elapsed_seconds": round(time.time() - start_time, 1),
        "scientific_notice": (
            "Research-support report writer only; not a clinical diagnostic tool. "
            "Trained with zero AlphaGenome outputs."
        ),
    }
    (OUT_DIR / "eval_metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    shutil.make_archive(str(ZIP_PATH.with_suffix("")), "zip", root_dir=str(OUT_DIR))
    size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(f"\nDONE! Download this file from Kaggle Output:\n  {ZIP_PATH} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
