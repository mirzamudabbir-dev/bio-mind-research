# BioMind — Status, MVP Scope & Next-Step Plan

A plain-language roadmap mapping what is **done**, what is **left**, what is **already enough for a strong MVP**, and what features are **worth building next**.

> **Precedence:** Follows `AGENTS.md` → `docs/ANTIGRAVITY_BUILD_GUIDE.md` → `docs/BioMind_Implementation_and_Validation_Addendum.docx` → `docs/BioMind_Major_Project.pdf` (historical vision only).
> **Research use only:** BioMind is a research-support platform, not a clinical diagnostic tool.
> **Final Goal (Non-Negotiable):** Build **everything** in this plan — not a single feature left out — including fine-tuning (`DNABERT-2`, `Qwen3-0.6B`), full bioinformatics integrations, rigorous evaluation, and a proper research-grade application.

---

## 1. Live System Snapshot

- **Web app:** https://biomind-lab.pages.dev *(Cloudflare Pages, auto-deploys from `main`)*
- **Edge gateway:** https://biomind-edge-gateway.mirzamudabbir04.workers.dev *(Cloudflare Worker — routing, auth header forwarding, CORS, queue guard)*
- **API (CPU, scale-to-0):** https://mirzamudabbir-dev--biomind-app-api.us-east.modal.run *(Modal.com)*
- **AI worker (L4 GPU, scale-to-0):** Modal `biomind-app` → `run_gpu_worker_drain` *(24 GB VRAM: `Qwen3-4B` + `NT-500M` + `DNABERT-2-117M` + `BGE-small` + `BGE-reranker` + optional `AlphaGenome` API; wakes on demand, exits back to \$0/sec idle, max 2 containers)*
- **Model cache:** Modal Volume `biomind-model-cache` *(~13 GB, ~\$1.17/month; also keeps `Qwen3-0.6B` cached as baseline)*
- **Database & Auth:** Supabase PostgreSQL 17 + `pgvector` + FTS + Auth *(25 tables, all RLS-enabled, 0 unindexed FKs, 417 indexed chunks, migrations `0001`–`0006`)*
- **Storage & Queue:** Cloudflare R2 (`biomind-docs`) + Cloudflare Queues (`research-jobs` + DLQ)
- **GitHub:** https://github.com/mirzamudabbir-dev/bio-mind-research *(branch: `main`)*
- **Removed / forbidden:** **No Redis. No Celery.**

---

## 2. Completed

### Core engineering (Phases 0–7)
- [x] **Phase 0 — Preserve & pin baseline:** Preserved local prototype & `models/dnabert2-mps` snapshot, pinned all 4 model SHAs (`DNABERT-2-117M`, `Qwen3-0.6B`, `BGE-small-en-v1.5`, `BGE-reranker-base`), replaced deprecated `fitz` with `pymupdf`, added `pytest` setup and `.env.example`.
- [x] **Phase 1 — Input validation:** Typed Pydantic v2 schemas for raw/FASTA DNA sequences, genetic variants (`rsID`, `HGVS`, genomic coordinates with **mandatory** `GRCh37`/`GRCh38`), and combined sequence + variant requests.
- [x] **Phase 2 — Persistent hybrid RAG:** Cloudflare R2 file storage, PyMuPDF/lxml parsing, section-aware chunking, `BGE-small-en-v1.5` (384-dim text vectors), PostgreSQL `pgvector` + Full-Text Search + Python RRF + `BGE-reranker-base`, idempotent ingestion.
- [x] **Phase 3 — Genomic services:** `DNABERT-2` wrapper (token-aware windows, exact 1-based positions, masked mean pooling, 768-dim DNA vectors kept separate from text vectors), NCBI BLASTn adapter (XML parsing, retries, uncertainty states), Ensembl VEP/annotation adapter (explicit `GRCh37`/`GRCh38`, conflict flags).
- [x] **Phase 4 — LangGraph workflow:** Typed state, conditional/parallel sequence & variant routing, deterministic `evidence_verification` node before generation, `Qwen3-0.6B` structured report (facts, computed results, literature findings, interpretation, uncertainty/limitations), PostgreSQL checkpointing.
- [x] **Phase 5 — Async architecture:** FastAPI (`/api/v1/*`), Cloudflare Queues (`http_pull` + DLQ), Python pull-consumer worker (`drain_queue_once()` + local loop), atomic idempotent job claim/complete/fail in Postgres, duplicate-delivery/retry tests.
- [x] **Phase 6 — Web app UI:** React + Vite + TypeScript + Tailwind CSS with all 3 input modes, inline validation, live job polling, and structured report viewer with citations.
- [x] **Phase 7 — Evaluation, Docker & CI:** Pure-Python RAG metrics (`Recall@K`, `Precision@K`, `MRR`, `nDCG@K`, `citation_correctness`), `scripts/evaluate_rag.py` (offline + live tested against Supabase), `docker/Dockerfile.api`, `docker/Dockerfile.worker`, `docker/docker-compose.yml`, `.github/workflows/ci.yml` (with Redis/Celery dependency guard), clean `README.md`.

### Product features added beyond base spec
- [x] **User accounts & profiles:** Supabase Auth email/password sign-in/sign-up (email confirmation disabled for testing), editable display name & institution.
- [x] **Saved research history:** **My Research** tab with **Open report** and **Reuse inputs**.
- [x] **Team collaboration:** **Projects** tab with `owner` / `editor` / `viewer` roles and email invites (pending invites auto-link on signup).
- [x] **Web document uploads:** **Knowledge Base** tab supporting `.pdf`, `.xml`, `.txt`, and `.md` (up to 20 MB) → R2 → Queue → Worker → scoped searchable chunks (`paper1.pdf`–`paper3.pdf` stay shared; `Genomic_Data_101.pdf` indexed privately with 241 chunks).
- [x] **Database security hardening (`0005`):** RLS enabled on LangGraph checkpoint tables; RPC execute revoked on sign-up trigger function.
- [x] **Low-RAM 8 GB laptop mode (`BIOMIND_LOW_RAM=true`):** Validated 5/5 multi-query benchmark on M1 Air (unload + cache clear after each model call).
- [x] **Cloud deployment:** Cloudflare Pages (`biomind-lab.pages.dev`), Cloudflare Worker (`biomind-edge-gateway` with Auth forwarding, CORS, and double-queue guard), and Modal.com scale-to-0 CPU API + T4 GPU worker with pre-cached models.
- [x] **Multi-sequence DNA comparison mode (`compare`):** Compare 2–20 DNA sequences (raw/FASTA cards or multi-FASTA import) with SHA-256 exact/duplicate grouping, reverse-complement detection, deterministic Needleman–Wunsch global alignment (with bounded DP fallback), per-sequence stats (length, GC%/AT%, base counts, deduplicated NCBI BLASTn), optional deduplicated `DNABERT-2` cosine similarity, N×N identity matrix, aligned diff viewer, combined LangGraph dossier, `POST /api/v1/sequences/compare`, migration `0006_comparison_mode.sql`, and Markdown export.
- [x] **Evidence-grounded Species Identification Card (`sequence` & `compare`):** NCBI BLASTn (`core_nt` + `megablast` + `RTOE`-aware polite polling) + official NCBI Taxonomy `taxid`/lineage & Last Common Ancestor (LCA) consensus (excluding synthetic constructs), reference-grounded `DNABERT-2-117M` (768-dim) and `NT-v2-500M` (1024-dim) concordance against fetched NCBI reference segments, user-entered organism mismatch warnings, `SpeciesIdCard` UI, and Markdown export.
- [x] **DNABERT-S Instant Species Panel + ORF → UniProt/GO Protein Card:** Added `zhihan1996/DNABERT-S` (117M, 768-dim separate space) with a curated 18-locus multi-kingdom reference panel (`/models/species_panel/panel.json`, strict out-of-panel & near-tie rejection), plus 6-frame ORF translation → EMBL-EBI HMMER (`phmmer`, Swiss-Prot) → UniProtKB enrichment (gene, protein, organism/`taxid`, function summary, subcellular location, Pfam/InterPro domains, GO terms), wired into `ProteinFunctionCard.tsx` and Markdown export.
- [x] **Automated tests:** 124 unit tests passing + 4 slow model smoke tests passing + clean frontend build.

---

## 3. MVP-Enough Checklist

BioMind is **already MVP-complete** for a live demo, major project submission, or team testing — with just **one** quick live check left to confirm end-to-end on the cloud:

| Check | Status |
| --- | --- |
| Users can sign up, sign in, and edit their profile online | Ready (live) |
| Users can create team projects and invite teammates by email | Ready (live) |
| Users can upload `.pdf`/`.xml`/`.txt`/`.md` papers into their private/team Knowledge Base | Verified live |
| Users can submit sequence, variant, and combined research jobs and view structured, cited reports | Verified live (Tests 1–4) |
| Worker handles duplicate deliveries, retries, DLQ, and scales back to \$0 idle | Ready |
| Scientific safety: explicit genome assembly, no invented annotations, uncertainty reported | Ready |
| Public GitHub repo with CI, Dockerfiles, tests, and zero committed secrets | Ready |

**MVP Live Verification:**
- [x] Verified **DNA sequence** (Test 1), **`rsID` variant** (Test 2), **coordinate variant** (Test 3), **combined unanchored sequence + `rsID`** (Test 4), and **Knowledge Base / My Research / Projects** (Test 5) end-to-end on **https://biomind-lab.pages.dev** with Modal T4 scale-to-0.

---

## 4. Remaining (Not Built Yet)

### A. Engineering gaps from Build Guide & Addendum
- [x] **Extra variant/gene database adapters:**
  - [x] Dedicated **ClinVar** adapter (clinical submissions, 0–4 review stars, conflicting interpretations).
  - [x] Dedicated **gnomAD** adapter (combined exome + genome population allele frequencies, `gnomad_r4` / `gnomad_r2_1`).
  - [ ] Dedicated **dbSNP** adapter (canonical rsID lookup/metadata).
  - [ ] Dedicated **GTEx** adapter (tissue-specific gene expression).
- [x] **Standalone API endpoints (Section 10 of Build Guide — Tier 2 #3):**
  - [x] `POST /api/v1/sequences/analyze` & `GET /api/v1/sequences/{analysis_id}`
  - [x] `POST /api/v1/sequences/compare` (multi-sequence / multi-FASTA comparison)
  - [x] `POST /api/v1/variants/annotate` & `GET /api/v1/variants/{identifier}`
  - [x] `GET /api/v1/files/{file_id}` (metadata + 5-min signed R2 URL; `POST /api/v1/files/upload-url` stays `501` in favor of direct upload)
- [x] **Live literature search on Modal (Tier 2 #2):** `GET /api/v1/literature/search` delegates to scale-to-0 CPU function `search_literature_remote` (uses cached `BGE-small` + `BGE-reranker` FP32 on CPU, \$0 idle, zero GPU billing) with full UI search panel in **Knowledge Base**.
- [x] **Direct PubMed / Europe PMC paper importer (Tier 2 #1):** `GET /api/v1/literature/europepmc/search` + `POST /api/v1/literature/import` (full-text JATS XML for open-access PMCIDs, structured abstract XML fallback) wired into **Knowledge Base** → R2 → Queue → Worker.
- [x] **Modal T4 latency & credit cost benchmark (Tier 2 #4):** `scripts/benchmark_modal_t4.py` + saved summary in `docs/benchmarks/modal_t4_baseline.json`.
- **Batch bioinformatics input:** `.vcf` file upload and parsing (`cyvcf2`) plus BioPython helper utilities.
- [x] **Report export formats (client-side):** Download any report as **PDF**, **CSV (Excel-ready UTF-8 BOM)**, **TSV**, **Markdown (`.md`)**, **BibTeX (`.bib`)**, or **JSON**, plus a dedicated full-page **Report view**.
- [x] **Dedicated ClinVar + gnomAD adapters** wired into LangGraph, conflict verification, and Modal T4 worker.
- [x] **Delete/remove & R2 report archiving (Tier 1 #3):** Delete personal/project documents (Postgres + Cloudflare R2 cleanup; shared starter PDFs protected), owner can remove non-owner teammates/invites, and finished reports archive automatically to Cloudflare R2 (`report_r2_key`) with 5-minute signed download URLs.
- **Storage & DB polish:**
  - `model_predictions` table (only needed once fine-tuned prediction heads exist).
  - SQLAlchemy 2 + Alembic (optional — current raw SQL `migrations/0001`–`0006` with `psycopg` already works cleanly).
- [x] **Expanded RAG benchmark & live citation check (Tier 1 #4):** 18-question benchmark grounded in all 4 live PDFs (`paper1.pdf`, `paper2.pdf`, `paper3.pdf`, `Genomic_Data_101.pdf` + 2 out-of-corpus trick questions). Live comparison (`docs/benchmarks/rag_eval_baseline.json`): Hybrid RRF Recall@5 `1.0000`, MRR `0.9062 → 0.9375` (`+0.0313` w/ reranker), nDCG@5 `0.9308 → 0.9539` (`+0.0231`), out-of-corpus rerank scores `-8.73` & `-9.46` (2/2 flagged below `0.0`), Qwen bracket citations `1.0000` (0 fabricated across 3 checked queries).
- **Deeper Phase 7 evaluation & observability:**
  - Modal T4 benchmark logging cold start, queue wait, API latency, GPU VRAM, and error rate across repeated/long queries.
  - **MLflow** experiment tracking.
  - [x] Confirmed green runs of `.github/workflows/ci.yml` on GitHub.

### B. Long-term research vision from Original PDF (explicitly future scope)
- [x] **Kaggle free-GPU LoRA fine-tuning scripts + 1-page guide (`experiments/kaggle/`, `docs/BioMind_Kaggle_FineTuning_Guide.pdf`):** Ready-to-run scripts for `DNABERT-2-117M` (LoRA + Triton fallback), `NT-v2-500M` (LoRA, exact same `promoter_all` split signature), and `Qwen/Qwen3-4B` (4-bit QLoRA, zero AlphaGenome data). Run on Kaggle T4 x2 (30 free hrs/week) → download `.zip` adapters to `data/adapters/` → upload to Modal Volume `biomind-model-cache`.
- **Fine-tuning `DNABERT-2` & `NT-v2-500M` (execution & Modal upload pending):** Run Kaggle scripts, verify `eval_metrics.json`, upload adapters to Modal Volume, compare AUROC/AUPRC/F1/MCC/Brier side by side.
- **Fine-tuning `Qwen3-4B` QLoRA (execution & Modal upload pending):** Run Kaggle script, compare `base` vs `fine-tuned` (`Qwen3-0.6B` baseline retained in cache), upload adapter to Modal Volume.
- **Cross-modal DNA ↔ text fusion** (explicitly out of scope until trained and evaluated).
- [x] **Modal L4 upgrade (`Qwen3-4B` + `NT-500M` + optional `AlphaGenome` v2 API):** Upgraded `run_gpu_worker_drain` from T4 (16 GB) to **NVIDIA L4 (24 GB)**, added pinned `Qwen/Qwen3-4B` (keeping `Qwen3-0.6B` cached as baseline), wired `InstaDeepAI/nucleotide-transformer-v2-500m-multi-species` (1024-dim separate space) alongside `DNABERT-2-117M`, and added optional `AlphaGenomeAdapter` (GRCh38 only, non-commercial research use only, gated on `ALPHAGENOME_API_KEY`).
- **Larger biological models:**
  - [x] **Nucleotide Transformer 500M** inference integrated alongside `DNABERT-2` (benchmark comparison study pending in Tier 3).
  - [x] **AlphaGenome** API adapter wired (live scoring activates once `ALPHAGENOME_API_KEY` is added to Modal secret `biomind-env`; non-commercial research only, https://alphagenome.google/terms).
- **Human-in-the-loop review** workflow and richer contradiction/evidence comparison tables in the UI.
- **Expanded curated scientific corpus:** bulk ingestion of open-access PubMed/PMC papers targeting specific genes/diseases.

---

## 5. Recommended Next Features (Prioritized)

### Tier 1 — High impact, low effort *(do these first)*
1. **Verify live Modal T4 end-to-end** — Run 1 sequence, 1 variant, and 1 upload on `biomind-lab.pages.dev` and confirm GitHub Actions CI is green. *(Effort: ~15 min)*
2. **Add ClinVar + gnomAD adapters** — Huge scientific upgrade for variant reports: real clinical submission counts, review stars, conflicts, and population allele frequencies with exact source versions. *(Effort: medium-low)*
3. **Add `DELETE` & download controls in UI** — Let project owners remove uploaded documents, remove team members, and download saved reports as Markdown/PDF (stored in R2). *(Effort: low)*
4. **Domain-specific RAG benchmark (15–30 labeled questions)** — Grounded in real papers (including `Genomic_Data_101.pdf` + 1–2 gene-specific open-access papers) + live Qwen citation verification. *(Effort: low-medium)*

### Tier 2 — Strong academic / product upgrades *(pick as time allows)*
5. **Direct PubMed / Europe PMC paper importer** — Paste a PMID/DOI (or search keywords) in the **Knowledge Base** tab to pull open-access papers automatically instead of uploading PDFs one by one.
6. **Enable live `GET /api/v1/literature/search` on Modal** — Expose a lightweight search function (or CPU ONNX embedder) so users can search their Knowledge Base directly inside the web app.
7. **Live T4 performance & cost dashboard script** — Log cold start, inference time per stage, VRAM, and estimated cost per query against the \$30/month Modal credit.
8. **Standalone `/sequences/analyze` and `/variants/annotate` endpoints** — Matches the full Section 10 API contract for scripts or external integrations.

### Tier 3 — Stretch / research thesis goals *(only after Tiers 1–2)*
9. **VCF upload (`cyvcf2`)** — Annotate a small list of variants from one uploaded `.vcf` file (capped safely for research use).
10. **GTEx tissue expression adapter** — Show which tissues express the identified gene most strongly.
11. **Fine-tuned `DNABERT-2` head + MLflow tracking** — Evaluate on a public benchmark (e.g., GUE) and log reproducible experiments.
12. **Fine-tuned `Qwen3-0.6B` comparison study** — Side-by-side table of `base` vs `fine-tuned` vs `base + RAG` vs `fine-tuned + RAG` for your final project report/paper.
13. **Compare Nucleotide Transformer 500M** against `DNABERT-2` on Modal GPU.

---

## 6. Rules That Must Not Change

- **No Redis. No Celery.** Use PostgreSQL (`pgvector` + FTS + LangGraph checkpointer), Cloudflare Queues, and Cloudflare R2.
- **Never mix embedding spaces:** Keep 768-dim `DNABERT-2` DNA vectors separate from 384-dim `BGE-small-en-v1.5` text vectors.
- **Never guess genome assembly:** Coordinate-based variants always require explicit `GRCh37` or `GRCh38`.
- **Never fabricate evidence or diagnose:** Preserve source IDs/versions, report conflicts/uncertainty, and keep the research-only disclaimer.
- **Protect Modal \$30/month credits:** Keep `min_containers=0` and short `scaledown_window` — never run a 24/7 idle polling loop on a GPU.
- **Never commit secrets:** Keep `.env`, `apps/frontend/.env.local`, `models/`, and `data/artifacts/` out of Git.
