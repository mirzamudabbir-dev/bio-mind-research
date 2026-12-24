"""Standalone Python pull-worker loop (NO Celery, NO Redis).

Handles both:
- `research` runs (scoped to user/project docs + shared starter PDFs)
- `literature_ingest` uploads (R2 -> parse -> chunk -> BGE embed -> Supabase)

Usage:
    .venv/bin/python -m apps.worker.app.main
"""

from __future__ import annotations

import os
import time

import psycopg

from apps.worker.app.job_runner import process_queue_message
from apps.worker.app.queue_consumer import CloudflareQueueConfig, CloudflareQueuePullClient
from biomind.agents import build_biomind_graph, create_postgres_checkpointer
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.alignment import NcbiBlastAdapter
from biomind.bioinformatics.variants import EnsemblVariantAdapter
from biomind.env import load_dotenv
from biomind.models.dna import DnaBert2Encoder
from biomind.models.llm import QwenTextGenerator
from biomind.persistence import R2Config, R2Storage, build_r2_client
from biomind.persistence.jobs import PostgresJobStore
from biomind.persistence.workspace import PostgresWorkspaceStore
from biomind.rag.embeddings import BgeTextEmbedder
from biomind.rag.reranking import BgeReranker
from biomind.rag.retrieval import BioMindHybridRetriever, PostgresRAGStore


def run_worker_forever(*, poll_interval_seconds: float = 2.0) -> None:
    load_dotenv()

    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("DATABASE_URL is missing in .env.")

    q_config = CloudflareQueueConfig.from_env()
    q_client = CloudflareQueuePullClient(q_config)
    worker_id = os.environ.get("BIOMIND_WORKER_ID", "biomind-worker-1")

    r2_storage = None
    try:
        r2_cfg = R2Config.from_env()
        r2_storage = R2Storage(build_r2_client(r2_cfg), r2_cfg.bucket_name)
    except ValueError:
        print("Warning: R2 not configured; literature_ingest jobs will fail cleanly.")

    dna_encoder = DnaBert2Encoder()
    blast_adapter = NcbiBlastAdapter(database="nt")
    variant_adapter = EnsemblVariantAdapter()
    embedder = BgeTextEmbedder()
    reranker = BgeReranker()
    llm = QwenTextGenerator()

    with psycopg.connect(database_url) as conn, create_postgres_checkpointer(database_url) as checkpointer:
        job_store = PostgresJobStore(conn)
        workspace_store = PostgresWorkspaceStore(conn)
        rag_store = PostgresRAGStore(conn)

        def build_scoped_graph(user_id: str | None, project_id: int | None):
            allowed_projects: list[int] | None = None
            if project_id is not None:
                allowed_projects = [project_id]
            elif user_id is not None:
                allowed_projects = workspace_store.get_active_project_ids(user_id)

            retriever = BioMindHybridRetriever(
                store=rag_store,
                embedder=embedder,
                reranker=reranker,
                final_top_k=5,
                owner_user_id=user_id,
                allowed_project_ids=allowed_projects,
                include_shared_samples=True,
            )
            deps = WorkflowDependencies(
                dna_encoder=dna_encoder,
                blast_adapter=blast_adapter,
                variant_adapter=variant_adapter,
                retriever=retriever,
                reranker=reranker,
                llm=llm,
            )
            return build_biomind_graph(deps, checkpointer=checkpointer)

        print(f"BioMind pull worker '{worker_id}' started (Cloudflare Queues + Postgres).")
        while True:
            messages = q_client.pull(batch_size=1, visibility_timeout_ms=300_000)
            if not messages:
                time.sleep(poll_interval_seconds)
                continue

            acks: list[str] = []
            retries: list[tuple[str, int]] = []
            for msg in messages:
                print(f"Pulled job message: {msg.body} (attempt {msg.attempts})")
                result = process_queue_message(
                    lease_id=msg.lease_id,
                    body=msg.body,
                    job_store=job_store,
                    graph_factory=build_scoped_graph,
                    r2_storage=r2_storage,
                    rag_store=rag_store,
                    embedder=embedder,
                    worker_id=worker_id,
                )
                print(f"  -> {result.job_id}: {result.outcome}")
                if result.outcome == "retry":
                    retries.append((msg.lease_id, result.retry_delay_seconds))
                else:
                    acks.append(msg.lease_id)

            q_client.ack_and_retry(ack_lease_ids=acks, retries=retries)


if __name__ == "__main__":
    run_worker_forever()
