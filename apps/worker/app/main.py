"""Standalone Python pull-worker loop (NO Celery, NO Redis).

Handles both:
- `research` runs (scoped to user/project docs + shared starter PDFs)
- `literature_ingest` uploads (R2 -> parse -> chunk -> BGE embed -> Supabase)

Usage:
    # Continuous local polling loop:
    .venv/bin/python -m apps.worker.app.main

    # On-demand drain (used by Modal scale-to-zero GPU jobs):
    drain_queue_once(max_messages=20)
"""

from __future__ import annotations

import os
import time

import psycopg

from apps.worker.app.job_runner import process_queue_message
from apps.worker.app.queue_consumer import CloudflareQueueConfig, CloudflareQueuePullClient
from biomind.agents import build_biomind_graph, create_postgres_checkpointer
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.alignment import (
    NcbiBlastAdapter,
    NcbiTaxonomyAdapter,
    SpeciesReferencePanel,
)
from biomind.bioinformatics.sequence import EbiHmmerProteinAdapter
from biomind.bioinformatics.variants import (
    AlphaGenomeAdapter,
    ClinVarAdapter,
    EnsemblVariantAdapter,
    GnomadAdapter,
)
from biomind.env import load_dotenv
from biomind.models.dna import DnaBert2Encoder, DnaBertSEncoder, NucleotideTransformerEncoder
from biomind.models.llm import QwenTextGenerator
from biomind.persistence import R2Config, R2Storage, build_r2_client
from biomind.persistence.db import ThreadLocalConnection
from biomind.persistence.jobs import PostgresJobStore
from biomind.persistence.workspace import PostgresWorkspaceStore
from biomind.rag.embeddings import BgeTextEmbedder
from biomind.rag.reranking import BgeReranker
from biomind.rag.retrieval import BioMindHybridRetriever, PostgresRAGStore


def _build_worker_context():
    load_dotenv()

    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("DATABASE_URL is missing in .env.")

    q_client = CloudflareQueuePullClient(CloudflareQueueConfig.from_env())
    worker_id = os.environ.get("BIOMIND_WORKER_ID", "biomind-worker-1")

    r2_storage = None
    try:
        r2_cfg = R2Config.from_env()
        r2_storage = R2Storage(build_r2_client(r2_cfg), r2_cfg.bucket_name)
    except ValueError:
        print("Warning: R2 not configured; literature_ingest jobs will fail cleanly.")

    enable_nt = os.environ.get("BIOMIND_ENABLE_NT", "").strip().lower() in {"1", "true", "yes", "on"}
    species_panel = SpeciesReferencePanel.from_json_file()
    models = {
        "dna_encoder": DnaBert2Encoder(),
        "dnabert_s_encoder": DnaBertSEncoder() if species_panel is not None else None,
        "species_panel": species_panel,
        "nt_encoder": NucleotideTransformerEncoder() if enable_nt else None,
        "blast_adapter": NcbiBlastAdapter(
            database="core_nt",
            megablast=True,
            poll_interval_seconds=12.0,
            max_polls=15,  # up to ~180 s + RTOE wait; avoids exhausting 600s Modal budget
            hitlist_size=25,
        ),
        "taxonomy_adapter": NcbiTaxonomyAdapter(),
        "protein_adapter": EbiHmmerProteinAdapter(),
        "variant_adapter": EnsemblVariantAdapter(),
        "clinvar_adapter": ClinVarAdapter(),
        "gnomad_adapter": GnomadAdapter(),
        "alphagenome_adapter": AlphaGenomeAdapter(),
        "embedder": BgeTextEmbedder(),
        "reranker": BgeReranker(),
        "llm": QwenTextGenerator(),
    }
    return database_url, q_client, worker_id, r2_storage, models


def _process_batch(
    messages,
    *,
    q_client: CloudflareQueuePullClient,
    job_store: PostgresJobStore,
    build_scoped_graph,
    r2_storage,
    rag_store: PostgresRAGStore,
    embedder: BgeTextEmbedder,
    worker_id: str,
) -> int:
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
            lease_seconds=600,
        )
        print(f"  -> {result.job_id}: {result.outcome}")
        if result.outcome == "retry":
            retries.append((msg.lease_id, result.retry_delay_seconds))
        else:
            acks.append(msg.lease_id)

    q_client.ack_and_retry(ack_lease_ids=acks, retries=retries)
    return len(messages)


def _make_graph_factory(workspace_store, rag_store, checkpointer, models):
    def build_scoped_graph(user_id: str | None, project_id: int | None):
        allowed_projects: list[int] | None = None
        scoped_owner_id: str | None = user_id
        if project_id is not None:
            allowed_projects = [project_id]
            scoped_owner_id = None  # strict project scope (shared samples + this project only)
        elif user_id is not None:
            allowed_projects = workspace_store.get_active_project_ids(user_id)

        retriever = BioMindHybridRetriever(
            store=rag_store,
            embedder=models["embedder"],
            reranker=models["reranker"],
            final_top_k=5,
            owner_user_id=scoped_owner_id,
            allowed_project_ids=allowed_projects,
            include_shared_samples=True,
        )
        deps = WorkflowDependencies(
            dna_encoder=models["dna_encoder"],
            dnabert_s_encoder=models["dnabert_s_encoder"],
            species_panel=models["species_panel"],
            nt_encoder=models["nt_encoder"],
            blast_adapter=models["blast_adapter"],
            taxonomy_adapter=models["taxonomy_adapter"],
            protein_adapter=models["protein_adapter"],
            variant_adapter=models["variant_adapter"],
            clinvar_adapter=models["clinvar_adapter"],
            gnomad_adapter=models["gnomad_adapter"],
            alphagenome_adapter=models["alphagenome_adapter"],
            retriever=retriever,
            reranker=models["reranker"],
            llm=models["llm"],
        )
        return build_biomind_graph(deps, checkpointer=checkpointer)

    return build_scoped_graph


def drain_queue_once(
    *,
    max_messages: int = 20,
    max_empty_polls: int = 2,
    empty_poll_sleep_seconds: float = 1.5,
) -> int:
    """Pull and process available Cloudflare Queue messages, then exit (scale-to-zero friendly)."""
    database_url, q_client, worker_id, r2_storage, models = _build_worker_context()
    processed = 0
    empty_polls = 0

    conn = ThreadLocalConnection(database_url, connect_timeout=20, autocommit=False)
    try:
        with create_postgres_checkpointer(database_url) as checkpointer:
            job_store = PostgresJobStore(conn)
            workspace_store = PostgresWorkspaceStore(conn)
            rag_store = PostgresRAGStore(conn)
            build_scoped_graph = _make_graph_factory(workspace_store, rag_store, checkpointer, models)

            while processed < max_messages:
                messages = q_client.pull(batch_size=1, visibility_timeout_ms=600_000)
                if not messages:
                    empty_polls += 1
                    if empty_polls >= max_empty_polls:
                        break
                    time.sleep(empty_poll_sleep_seconds)
                    continue

                empty_polls = 0
                processed += _process_batch(
                    messages,
                    q_client=q_client,
                    job_store=job_store,
                    build_scoped_graph=build_scoped_graph,
                    r2_storage=r2_storage,
                    rag_store=rag_store,
                    embedder=models["embedder"],
                    worker_id=worker_id,
                )
    finally:
        conn.close()

    return processed


def run_worker_forever(*, poll_interval_seconds: float = 2.0) -> None:
    database_url, q_client, worker_id, r2_storage, models = _build_worker_context()

    conn = ThreadLocalConnection(database_url, connect_timeout=20, autocommit=False)
    try:
        with create_postgres_checkpointer(database_url) as checkpointer:
            job_store = PostgresJobStore(conn)
            workspace_store = PostgresWorkspaceStore(conn)
            rag_store = PostgresRAGStore(conn)
            build_scoped_graph = _make_graph_factory(workspace_store, rag_store, checkpointer, models)

            print(f"BioMind pull worker '{worker_id}' started (Cloudflare Queues + Postgres).")
            while True:
                messages = q_client.pull(batch_size=1, visibility_timeout_ms=600_000)
                if not messages:
                    time.sleep(poll_interval_seconds)
                    continue

                _process_batch(
                    messages,
                    q_client=q_client,
                    job_store=job_store,
                    build_scoped_graph=build_scoped_graph,
                    r2_storage=r2_storage,
                    rag_store=rag_store,
                    embedder=models["embedder"],
                    worker_id=worker_id,
                )
    finally:
        conn.close()


if __name__ == "__main__":
    run_worker_forever()
