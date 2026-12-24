# BioMind

BioMind is a research-support platform for analyzing **DNA sequences**, **genetic variants** (`rsID`, `HGVS`, or explicit genome coordinates), and **scientific papers** — and turning them into source-attributed, structured research reports.

> **Research use only:** BioMind is not a clinical diagnostic tool. It never invents gene names, annotations, or clinical classifications, and it always requires an explicit genome assembly (`GRCh37` or `GRCh38`) for coordinate-based variants.

## Architecture

No Redis and no Celery are used anywhere in BioMind.

- **Web app:** React + Vite + TypeScript + Tailwind CSS (`apps/frontend/`)
- **API:** FastAPI + Python 3.12 (`apps/api/`)
- **Background jobs:** Cloudflare Queues (`http_pull`) + Python queue-pull worker (`apps/worker/`)
- **Edge gateway:** Cloudflare Worker (`cloudflare/worker/`) — lightweight routing and queue producer (no ML models)
- **Database & memory:** PostgreSQL + `pgvector` + PostgreSQL Full-Text Search + Python RRF + LangGraph Postgres checkpointer (Supabase)
- **File storage:** Cloudflare R2 (uploaded `.pdf`, `.xml`, `.txt`, `.md` papers)
- **Auth & collaboration:** Supabase Auth (email/password), editable user profiles, team **Projects** (`owner` / `editor` / `viewer`), and project-scoped Knowledge Base uploads

### Four-model baseline

| Role | Model | Precision | Output |
| --- | --- | --- | --- |
| DNA sequence representation | `zhihan1996/DNABERT-2-117M` | FP32 | 768-dim DNA vectors (kept separate from text vectors) |
| Language report generation | `Qwen/Qwen3-0.6B` | FP16 | Structured report text |
| Text embeddings | `BAAI/bge-small-en-v1.5` | FP32 | 384-dim text vectors |
| Cross-encoder reranking | `BAAI/bge-reranker-base` | FP16 | Relevance logits |

On **8 GB laptops** (such as MacBook Air M1), keep `BIOMIND_LOW_RAM=true` in `.env` so each model unloads from memory right after it finishes.

## Quick start (local)

### 1. Environment variables

Copy `.env.example` to `.env` and fill in your PostgreSQL (`DATABASE_URL`), Cloudflare Queues, Cloudflare R2, and Supabase Auth values. Never commit `.env` or secret keys.

Create `apps/frontend/.env.local` with the two public Supabase values:

```env
VITE_SUPABASE_URL=https://your-project.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=your-publishable-key
```

### 2. Install dependencies

```bash
uv sync --dev
npm --prefix apps/frontend install
```

### 3. Run database migrations

Apply the SQL files in `migrations/` (`0001` through `0005`) in order to your PostgreSQL / Supabase database.

### 4. Start the 3 local terminals

1. **API (FastAPI):**
   ```bash
   BIOMIND_EAGER_DB=1 .venv/bin/uvicorn apps.api.app.main:app --reload
   ```
2. **Pull worker (Cloudflare Queues + AI models):**
   ```bash
   .venv/bin/python -m apps.worker.app.main
   ```
3. **Web app (React + Vite):**
   ```bash
   npm --prefix apps/frontend run dev
   ```

## Tests & evaluation

```bash
# Fast unit tests (skips slow local model-weight smoke tests)
.venv/bin/python -m pytest -v

# Slow model smoke tests (uses local Hugging Face cache / MPS snapshot)
.venv/bin/python -m pytest -m slow -v

# Frontend TypeScript check & production build
npm --prefix apps/frontend run build

# Offline RAG evaluation metrics check (Recall@K, Precision@K, MRR, nDCG@K, citation check)
.venv/bin/python scripts/evaluate_rag.py --fixture tests/fixtures/rag_eval_sample.json --k 5

# Live RAG evaluation against PostgreSQL + pgvector + FTS
.venv/bin/python scripts/evaluate_rag.py --live --fixture tests/fixtures/rag_eval_sample.json --k 5
```

## Docker (optional)

Dockerfiles for the FastAPI backend and the Python pull worker live in `docker/` (no Redis, no Celery):

```bash
docker build -f docker/Dockerfile.api -t biomind-api .
docker build -f docker/Dockerfile.worker -t biomind-worker .
```

To run both together with your `.env`:

```bash
docker compose -f docker/docker-compose.yml up --build
```

## Repository map

- `apps/api/` — FastAPI routes (auth, projects, research jobs, literature upload & search)
- `apps/worker/` — Cloudflare Queues pull consumer and job runner (research + document ingestion)
- `apps/frontend/` — React web app (Auth gate, New Research, My Research, Projects, Knowledge Base)
- `biomind/` — Core Python package (models, bioinformatics validators/adapters, RAG, LangGraph, persistence, evaluation)
- `cloudflare/worker/` — Cloudflare Worker edge gateway / queue producer config
- `migrations/` — PostgreSQL schema & security hardening SQL migrations
- `scripts/` — Sample doc ingestion, multi-query RAM benchmark, and RAG evaluation CLI
- `docker/` — Dockerfiles and Compose config (API + worker only)
- `.github/workflows/ci.yml` — Automated unit tests, RAG fixture check, forbidden-dependency guard, and frontend build

## Known limitations

- **Starter PDFs are general genomics:** Default sample papers (`paper1.pdf`–`paper3.pdf`) verify RAG plumbing; upload topic-specific papers in the **Knowledge Base** tab for variant- or gene-specific grounding.
- **DNABERT-2 embeddings are features, not clinical scores:** The 768-dim DNA vectors are stored separately and are never treated as pathogenicity scores or mixed into 384-dim text search.
- **Small local LLM:** `Qwen3-0.6B` runs well locally in low-RAM mode, but careful verification checks stay mandatory and weak evidence is explicitly reported as uncertain.
- **Cloudflare Worker edge gateway:** Local development submits directly from FastAPI to Cloudflare Queues; deploying the edge Worker and cloud compute services is a separate deployment step.
- **No commits pushed to remote:** Add and push only after verifying `.env`, `models/`, and `data/artifacts/` remain ignored by `.gitignore`.
