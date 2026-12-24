# BIOMIND — AUTHORITATIVE PROJECT RULES

## 1. Document Authority

The following documents exist in docs/:

1. BioMind_Major_Project.pdf
2. BioMind_Implementation_and_Validation_Addendum.docx
3. ANTIGRAVITY_BUILD_GUIDE.md

Their authority is NOT equal.

- ANTIGRAVITY_BUILD_GUIDE.md is the authoritative engineering implementation specification.
- BioMind_Implementation_and_Validation_Addendum.docx records tested facts, validation results, limitations and revised architecture.
- BioMind_Major_Project.pdf is the ORIGINAL PROJECT VISION AND RESEARCH BLUEPRINT ONLY.

The original PDF contains architectural decisions that have since
been superseded. Do not copy its outdated infrastructure choices
into the implementation.

When documents conflict, follow this precedence:

1. AGENTS.md
2. ANTIGRAVITY_BUILD_GUIDE.md
3. Implementation and Validation Addendum
4. Original Major Project PDF

Preserve the original research objectives unless explicitly changed.

## 2. ABSOLUTE ARCHITECTURAL CONSTRAINTS

The following are mandatory:

- NO REDIS.
- NO CELERY.
- NO Redis-based caching.
- NO Redis-based LangGraph checkpointing.
- NO alternative message broker or task framework without explicit approval.

Use:

- FastAPI — Python backend.
- LangGraph — agent orchestration.
- LangChain — RAG components.
- PostgreSQL + pgvector — primary database and vector storage.
- PostgreSQL Full-Text Search — sparse retrieval.
- Python RRF — hybrid result fusion.
- Sentence Transformers BGE-small-en-v1.5 — text embeddings.
- BGE-reranker-base — cross-encoder reranking.
- DNABERT-2 117M — biological sequence model.
- Qwen3-0.6B — language model baseline.
- Cloudflare Workers — edge gateway and queue producer.
- Cloudflare Queues — asynchronous job delivery.
- Python queue-pull worker — actual background computation.
- Cloudflare R2 — object storage.

PostgreSQL is the source of truth.
LangGraph checkpoints must use PostgreSQL persistence.

Cloudflare Workers must never host PyTorch, Transformers,
DNABERT-2, Qwen or heavy model inference.

## 3. MODEL AND IMPLEMENTATION PRESERVATION

Inspect the existing repository before making changes.

Preserve the tested four-model loading and inference implementation.
Preserve the existing end-to-end prototype.

Do not replace working implementations without a demonstrated
technical reason and an explanation.

Do not silently change model IDs, model dimensions, dependencies,
input contracts or architecture.

## 4. SCIENTIFIC REQUIREMENTS

BioMind supports:

1. Raw DNA sequence input.
2. Genetic variant input.
3. Combined sequence and variant input.

Never invent genomic annotations, gene identities, disease
associations or scientific evidence.

Coordinate-based variants require explicit genome assembly.
Never silently assume GRCh37 or GRCh38.

Use source-attributed evidence and deterministic validation.
When evidence is insufficient, report uncertainty.

BioMind is a research-support platform, not a clinical
diagnostic tool.

## 5. IMPLEMENTATION DISCIPLINE

Follow ANTIGRAVITY_BUILD_GUIDE.md phase by phase.

Do not scaffold the entire application in one pass.

Before implementation:

1. Inspect the repository.
2. Read this file.
3. Read the implementation guide.
4. Read the validation addendum.
5. Consult the original PDF only for project vision and research context.
6. Identify existing code and working tests.
7. Present a minimal implementation plan.

After every phase, report:

- Files changed.
- Architecture decisions.
- Tests executed.
- Test results.
- Known limitations.
- Acceptance criteria.

Never reintroduce a superseded technology simply because it
appears in the original PDF.
