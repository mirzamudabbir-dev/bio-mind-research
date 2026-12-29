"""BioMind Modal.com deployment — scale-to-zero API + T4 GPU worker.

Architecture constraints preserved:
- NO Redis, NO Celery.
- Uses Supabase PostgreSQL + pgvector + Auth, Cloudflare R2, Cloudflare Queues.
- `min_containers=0` on BOTH functions -> $0/sec idle when no requests/jobs run.
- Short `scaledown_window=30` to protect the $30/month Starter credit.
- GPU worker NEVER polls in a 24/7 loop: FastAPI pushes the job message to
  Cloudflare Queues (`research-jobs`) and immediately calls
  `run_gpu_worker_drain.spawn()`, which pulls, processes, acks, and exits.

Quick commands (run from repo root):
  1. modal setup
  2. Create Modal secret named `biomind-env` from your `.env` (never commit secrets):
       modal secret create biomind-env \
         DATABASE_URL=... CF_ACCOUNT_ID=... CF_QUEUE_ID=... CF_QUEUE_API_TOKEN=... \
         R2_BUCKET_NAME=... R2_ENDPOINT_URL=... R2_ACCESS_KEY_ID=... R2_SECRET_ACCESS_KEY=... \
         SUPABASE_URL=... SUPABASE_PUBLISHABLE_KEY=... \
         GMAIL_SMTP_USER=... GMAIL_SMTP_APP_PASSWORD=... BIOMIND_APP_URL=...
  3. One-time model download into Modal Volume (~3-4 GB, ~$0.35/month):
       modal run deploy/modal_app.py::prepare_models
  4. Deploy live:
       modal deploy deploy/modal_app.py
"""

from __future__ import annotations

import os
from pathlib import Path

import modal

APP_NAME = "biomind-app"
MODEL_VOLUME_NAME = "biomind-model-cache"
SECRET_NAME = "biomind-env"

# Pinned model IDs & revisions (matches biomind/models/config.py).
DNA_MODEL_ID = "zhihan1996/DNABERT-2-117M"
DNA_MODEL_REVISION = "7bce263b15377fc15361f52cfab88f8b586abda0"
NT_MODEL_ID = "InstaDeepAI/nucleotide-transformer-v2-500m-multi-species"
NT_MODEL_REVISION = "06615c1660c892fc199840c18123f8385b3542a8"
LLM_BASELINE_MODEL_ID = "Qwen/Qwen3-0.6B"
LLM_BASELINE_MODEL_REVISION = "c1899de289a04d12100db370d81485cdf75e47ca"
LLM_MODEL_ID = "Qwen/Qwen3-4B"
LLM_MODEL_REVISION = "1cfa9a7208912126459214e8b04321603b3df60c"
EMBED_MODEL_ID = "BAAI/bge-small-en-v1.5"
EMBED_MODEL_REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
RERANK_MODEL_ID = "BAAI/bge-reranker-base"
RERANK_MODEL_REVISION = "2cfc18c9415c912f9d8155881c133215df768a70"

MODELS_MOUNT = "/models"
HF_CACHE_DIR = f"{MODELS_MOUNT}/hf_cache"
DNABERT_SNAPSHOT_DIR = f"{MODELS_MOUNT}/dnabert2-cuda"
DNABERT_S_MODEL_ID = "zhihan1996/DNABERT-S"
DNABERT_S_SNAPSHOT_DIR = f"{MODELS_MOUNT}/dnabert_s-cuda"
SPECIES_PANEL_PATH = f"{MODELS_MOUNT}/species_panel/panel.json"

app = modal.App(APP_NAME)
model_volume = modal.Volume.from_name(MODEL_VOLUME_NAME, create_if_missing=True)
biomind_secret = modal.Secret.from_name(SECRET_NAME)

# Light CPU image for FastAPI gateway (no PyTorch needed unless searching directly).
api_image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install(
        "boto3",
        "fastapi>=0.115,<1",
        "langchain-core>=0.3,<2",
        "langgraph>=0.4,<2",
        "langgraph-checkpoint-postgres>=2,<4",
        "lxml",
        "psycopg[binary]>=3.2,<4",
        "pydantic>=2,<3",
        "pymupdf>=2.3",
        "python-multipart>=0.0.37",
        "requests>=2.34.2",
        "uvicorn>=0.34,<1",
    )
    .env({"BIOMIND_DEVICE": "cpu"})
    .add_local_dir("biomind", remote_path="/root/biomind", ignore=["**/__pycache__/**"])
    .add_local_dir("apps/api", remote_path="/root/apps/api", ignore=["**/__pycache__/**"])
    .add_local_dir("apps/worker", remote_path="/root/apps/worker", ignore=["**/__pycache__/**"])
    .add_local_file("apps/__init__.py", remote_path="/root/apps/__init__.py")
)

# GPU worker image with the full validated 4-model PyTorch stack.
gpu_image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install(
        "boto3",
        "einops>=0.8.2",
        "fastapi>=0.115,<1",
        "huggingface-hub>=0.36.2",
        "langchain-core>=0.3,<2",
        "langgraph>=0.4,<2",
        "langgraph-checkpoint-postgres>=2,<4",
        "lxml",
        "psutil>=7.2.2",
        "psycopg[binary]>=3.2,<4",
        "pydantic>=2,<3",
        "pymupdf>=2.3",
        "python-multipart>=0.0.37",
        "requests>=2.34.2",
        "sentence-transformers<5",
        "torch>=2.5",
        "transformers>=4.51,<5",
        "uvicorn>=0.34,<1",
    )
    .pip_install(
        "alphagenome>=2.1.0",
        "grpcio",
        "pandas",
        "pyarrow",
    )
    .env(
        {
            "HF_HOME": HF_CACHE_DIR,
            "BIOMIND_DEVICE": "cuda",
            "BIOMIND_LOW_RAM": "false",  # L4 has 24 GB VRAM — all models fit together cleanly.
            "BIOMIND_ENABLE_NT": "true",
            "BIOMIND_DNA_MODEL_PATH": DNABERT_SNAPSHOT_DIR,
            "BIOMIND_DNA_MODEL_REVISION": DNA_MODEL_REVISION,
            "BIOMIND_LLM_MODEL_ID": LLM_MODEL_ID,
            "BIOMIND_LLM_MODEL_REVISION": LLM_MODEL_REVISION,
            "BIOMIND_EMBED_MODEL_REVISION": EMBED_MODEL_REVISION,
            "BIOMIND_RERANK_MODEL_REVISION": RERANK_MODEL_REVISION,
        }
    )
    .add_local_dir("biomind", remote_path="/root/biomind", ignore=["**/__pycache__/**"])
    .add_local_dir("apps/api", remote_path="/root/apps/api", ignore=["**/__pycache__/**"])
    .add_local_dir("apps/worker", remote_path="/root/apps/worker", ignore=["**/__pycache__/**"])
    .add_local_file("apps/__init__.py", remote_path="/root/apps/__init__.py")
)


@app.function(
    image=gpu_image,
    volumes={MODELS_MOUNT: model_volume},
    timeout=900,
    min_containers=0,
    scaledown_window=15,
)
def prepare_models() -> dict[str, str]:
    """One-time download of the 4 pinned models into Modal Volume (CPU only, cheap)."""
    from huggingface_hub import snapshot_download

    os.environ["HF_HOME"] = HF_CACHE_DIR

    snapshot_download(
        repo_id=DNA_MODEL_ID,
        revision=DNA_MODEL_REVISION,
        local_dir=DNABERT_SNAPSHOT_DIR,
    )
    # Apply the same Triton fallback patch so DNABERT-2 uses safe PyTorch attention.
    triton_file = Path(DNABERT_SNAPSHOT_DIR) / "flash_attn_triton.py"
    if triton_file.is_file():
        triton_file.write_text(
            "# Modal CUDA/PyTorch-compatible Triton fallback\n"
            "flash_attn_qkvpacked_func = None\n",
            encoding="utf-8",
        )

    for repo_id, rev in (
        (NT_MODEL_ID, NT_MODEL_REVISION),
        (LLM_MODEL_ID, LLM_MODEL_REVISION),
        (LLM_BASELINE_MODEL_ID, LLM_BASELINE_MODEL_REVISION),
        (EMBED_MODEL_ID, EMBED_MODEL_REVISION),
        (RERANK_MODEL_ID, RERANK_MODEL_REVISION),
    ):
        snapshot_download(repo_id=repo_id, revision=rev)

    model_volume.commit()
    return {
        "status": "cached",
        "dnabert2_dir": DNABERT_SNAPSHOT_DIR,
        "hf_home": HF_CACHE_DIR,
    }


@app.function(
    image=gpu_image,
    volumes={MODELS_MOUNT: model_volume},
    timeout=900,
    min_containers=0,
    scaledown_window=15,
)
def prepare_species_intelligence() -> dict:
    """Download/patch DNABERT-S (117M) and build the curated species reference panel on Modal Volume."""
    import json
    import sys
    from datetime import datetime, timezone

    import requests
    from huggingface_hub import snapshot_download

    if "/root" not in sys.path:
        sys.path.insert(0, "/root")

    os.environ["HF_HOME"] = HF_CACHE_DIR
    snapshot_download(repo_id=DNABERT_S_MODEL_ID, local_dir=DNABERT_S_SNAPSHOT_DIR)
    triton_file = Path(DNABERT_S_SNAPSHOT_DIR) / "flash_attn_triton.py"
    if triton_file.is_file():
        triton_file.write_text(
            "# Modal CUDA/PyTorch-compatible Triton fallback\n"
            "flash_attn_qkvpacked_func = None\n",
            encoding="utf-8",
        )

    from biomind.bioinformatics.alignment.species_panel import CURATED_SPECIES_PANEL
    from biomind.bioinformatics.sequence import parse_dna_sequence
    from biomind.models.dna.dnabert_s import DNABERT_S_EMBEDDING_DIM, DnaBertSEncoder

    encoder = DnaBertSEncoder(
        model_path_or_id=DNABERT_S_SNAPSHOT_DIR,
        device="cpu",
        dtype_name="float32",
        unload_after_use=False,
    )
    entries = []
    skipped = []
    for spec in CURATED_SPECIES_PANEL:
        try:
            r = requests.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
                params={
                    "db": "nuccore",
                    "id": spec.accession,
                    "seq_start": str(spec.seq_start),
                    "seq_stop": str(spec.seq_stop),
                    "strand": spec.strand,
                    "rettype": "fasta",
                    "retmode": "text",
                    "tool": "biomind-research",
                },
                timeout=20,
            )
            if r.status_code != 200 or not r.text.strip():
                skipped.append(f"{spec.species}/{spec.accession}: HTTP {r.status_code}")
                continue
            parsed = parse_dna_sequence(r.text, sequence_format="auto", allow_unknown_n=True)
            emb = encoder.encode_sequence(parsed.normalized_sequence)
            entries.append(
                {
                    "species": spec.species,
                    "common_name": spec.common_name,
                    "taxid": spec.taxid,
                    "kingdom": spec.kingdom,
                    "gene": spec.gene,
                    "accession": spec.accession,
                    "sequence_length": parsed.length,
                    "embedding": emb.pooled_embedding,
                }
            )
        except Exception as err:
            skipped.append(f"{spec.species}/{spec.accession}: {err}")

    panel_path = Path(SPECIES_PANEL_PATH)
    panel_path.parent.mkdir(parents=True, exist_ok=True)
    panel_payload = {
        "model_id": DNABERT_S_MODEL_ID,
        "embedding_dim": DNABERT_S_EMBEDDING_DIM,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "entries": entries,
    }
    panel_path.write_text(json.dumps(panel_payload), encoding="utf-8")
    model_volume.commit()
    return {
        "status": "ready",
        "dnabert_s_dir": DNABERT_S_SNAPSHOT_DIR,
        "panel_path": SPECIES_PANEL_PATH,
        "indexed_loci": len(entries),
        "skipped": skipped,
    }


@app.function(
    image=gpu_image,
    gpu=["L4", "A10G"],     # 24 GB VRAM: prefer L4, fall back to A10G if L4 is constrained.
    cpu=2.0,
    memory=8192,
    volumes={MODELS_MOUNT: model_volume},
    secrets=[biomind_secret],
    timeout=600,
    min_containers=0,       # CRITICAL: $0 idle when no jobs are running.
    scaledown_window=30,    # Short window to protect $30/month Starter credit.
    max_containers=2,       # Safety cap so runaway retries cannot burn credits.
)
def run_gpu_worker_drain(max_messages: int = 10) -> dict[str, int]:
    """Drain queued Cloudflare Queue jobs on L4 GPU, ack in Cloudflare, and exit."""
    import sys

    if "/root" not in sys.path:
        sys.path.insert(0, "/root")

    os.environ["HF_HOME"] = HF_CACHE_DIR
    os.environ["BIOMIND_DEVICE"] = "cuda"
    os.environ["BIOMIND_LOW_RAM"] = "false"
    os.environ["BIOMIND_ENABLE_NT"] = "true"
    os.environ["BIOMIND_DNA_MODEL_PATH"] = DNABERT_SNAPSHOT_DIR
    os.environ["BIOMIND_DNABERT_S_PATH"] = DNABERT_S_SNAPSHOT_DIR
    os.environ["BIOMIND_SPECIES_PANEL_PATH"] = SPECIES_PANEL_PATH
    os.environ["BIOMIND_LLM_MODEL_ID"] = LLM_MODEL_ID
    os.environ["BIOMIND_LLM_MODEL_REVISION"] = LLM_MODEL_REVISION

    from apps.worker.app.main import drain_queue_once

    processed = drain_queue_once(
        max_messages=max_messages,
        max_empty_polls=2,
        empty_poll_sleep_seconds=1.0,
    )
    return {"processed": processed}


@app.function(
    image=gpu_image,
    volumes={MODELS_MOUNT: model_volume},
    secrets=[biomind_secret],
    timeout=300,
    min_containers=0,       # Scale-to-zero CPU ingestion ($0 idle, no GPU needed).
    scaledown_window=30,
    max_containers=2,
    cpu=1.0,
    memory=2048,
)
def ingest_literature_remote(job_id: str) -> dict:
    """Process one literature_ingest job on CPU (R2 -> parse -> chunk -> BGE-small -> Postgres)."""
    import sys

    import psycopg

    if "/root" not in sys.path:
        sys.path.insert(0, "/root")

    os.environ["HF_HOME"] = HF_CACHE_DIR
    os.environ["BIOMIND_DEVICE"] = "cpu"
    os.environ["BIOMIND_LOW_RAM"] = "false"

    from apps.worker.app.job_runner import process_queue_message
    from biomind.persistence import R2Config, R2Storage, build_r2_client
    from biomind.persistence.jobs import PostgresJobStore
    from biomind.rag.embeddings import BgeTextEmbedder
    from biomind.rag.retrieval import PostgresRAGStore

    database_url = os.environ["DATABASE_URL"].strip()
    r2_cfg = R2Config.from_env()
    r2_storage = R2Storage(build_r2_client(r2_cfg), r2_cfg.bucket_name)
    embedder = BgeTextEmbedder(device="cpu", unload_after_use=False)

    with psycopg.connect(database_url, connect_timeout=20) as conn:
        result = process_queue_message(
            lease_id=f"modal-cpu-{job_id}",
            body={"job_id": job_id, "job_type": "literature_ingest"},
            job_store=PostgresJobStore(conn),
            r2_storage=r2_storage,
            rag_store=PostgresRAGStore(conn),
            embedder=embedder,
            worker_id="biomind-cpu-ingest-1",
        )
    return {"job_id": result.job_id, "outcome": result.outcome}


@app.function(
    image=gpu_image,
    volumes={MODELS_MOUNT: model_volume},
    secrets=[biomind_secret],
    timeout=120,
    min_containers=0,       # Scale-to-zero CPU search ($0 idle, no GPU billing).
    scaledown_window=30,
    max_containers=2,
    cpu=1.0,
    memory=2048,
)
def search_literature_remote(
    *,
    query: str,
    top_k: int = 5,
    owner_user_id: str | None = None,
    allowed_project_ids: list[int] | None = None,
) -> dict:
    """Hybrid pgvector + FTS + RRF + reranker search on CPU using cached Modal models."""
    import sys

    import psycopg

    if "/root" not in sys.path:
        sys.path.insert(0, "/root")

    os.environ["HF_HOME"] = HF_CACHE_DIR
    os.environ["BIOMIND_DEVICE"] = "cpu"
    os.environ["BIOMIND_RERANK_DTYPE"] = "float32"
    os.environ["BIOMIND_LOW_RAM"] = "false"

    from biomind.rag.embeddings import BgeTextEmbedder
    from biomind.rag.reranking import BgeReranker
    from biomind.rag.retrieval import PostgresRAGStore

    database_url = os.environ["DATABASE_URL"].strip()
    embedder = BgeTextEmbedder(device="cpu", unload_after_use=False)
    reranker = BgeReranker(device="cpu", unload_after_use=False)
    with psycopg.connect(database_url, connect_timeout=20) as conn:
        store = PostgresRAGStore(conn)
        res = store.hybrid_search(
            query,
            embedder,
            reranker=reranker,
            final_top_k=top_k,
            owner_user_id=owner_user_id,
            allowed_project_ids=allowed_project_ids,
            include_shared_samples=True,
        )
    return {
        "retrieval_run_id": res.retrieval_run_id,
        "query": res.query_text,
        "duration_ms": res.duration_ms,
        "passages": [p.__dict__ for p in res.passages],
    }


@app.function(
    image=api_image,
    secrets=[biomind_secret],
    min_containers=0,       # CRITICAL: $0 idle when nobody hits the API.
    scaledown_window=30,
    max_containers=4,
    cpu=0.5,
    memory=512,
)
@modal.asgi_app()
def api():
    """FastAPI web endpoint on Modal CPU; spawns T4 worker whenever a job is queued."""
    import sys

    import psycopg

    if "/root" not in sys.path:
        sys.path.insert(0, "/root")

    from apps.api.app.main import create_app
    from apps.worker.app.queue_consumer import CloudflareQueueConfig, CloudflareQueuePullClient
    from biomind.auth import SupabaseTokenVerifier
    from biomind.email import GmailInviteMailer
    from biomind.persistence import R2Config, R2Storage, build_r2_client
    from biomind.persistence.db import ThreadLocalConnection
    from biomind.persistence.jobs import PostgresJobStore
    from biomind.persistence.workspace import PostgresWorkspaceStore
    from biomind.rag.retrieval import PostgresRAGStore

    # Force safe Linux/CPU settings even if .env secret includes Mac-local values.
    os.environ["BIOMIND_DEVICE"] = "cpu"
    os.environ["BIOMIND_CORS_ORIGINS"] = (
        "https://biomind-lab.pages.dev,http://localhost:5173,http://127.0.0.1:5173,"
        "https://biomind-edge-gateway.mirzamudabbir04.workers.dev"
    )

    database_url = os.environ["DATABASE_URL"].strip()
    conn = ThreadLocalConnection(database_url, connect_timeout=20, autocommit=False)

    q_client = CloudflareQueuePullClient(CloudflareQueueConfig.from_env())

    def publish_and_spawn(message: dict) -> None:
        if message.get("job_type") == "literature_ingest":
            job_id = str(message.get("job_id") or "").strip()
            if job_id:
                try:
                    # Cheap, fast CPU path for PDF/XML/TXT/MD indexing — do NOT push an
                    # un-acked duplicate message onto the GPU Cloudflare Queue.
                    ingest_literature_remote.spawn(job_id=job_id)
                    return
                except Exception:
                    # Fall back to queue + worker drain if direct CPU spawn is unavailable.
                    q_client.push(message)
                    run_gpu_worker_drain.spawn()
                    return
        q_client.push(message)
        # Wake the scale-to-zero L4 GPU worker on demand (never idle-poll a GPU).
        run_gpu_worker_drain.spawn()

    r2_storage = None
    try:
        r2_cfg = R2Config.from_env()
        r2_storage = R2Storage(build_r2_client(r2_cfg), r2_cfg.bucket_name)
    except ValueError:
        r2_storage = None

    verifier = SupabaseTokenVerifier()
    auth_verifier = verifier if (verifier.supabase_url and verifier.publishable_key) else None

    def modal_search_handler(
        *,
        query: str,
        top_k: int = 5,
        owner_user_id: str | None = None,
        allowed_project_ids: list[int] | None = None,
    ) -> dict:
        return search_literature_remote.remote(
            query=query,
            top_k=top_k,
            owner_user_id=owner_user_id,
            allowed_project_ids=allowed_project_ids,
        )

    return create_app(
        job_store=PostgresJobStore(conn),
        workspace_store=PostgresWorkspaceStore(conn),
        auth_verifier=auth_verifier,
        queue_publisher=publish_and_spawn,
        r2_storage=r2_storage,
        rag_store=PostgresRAGStore(conn),
        embedder=None,
        reranker=None,
        search_handler=modal_search_handler,
        email_mailer=GmailInviteMailer(),
    )
