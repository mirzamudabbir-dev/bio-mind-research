"""Upload and index the three sample PDFs into real Cloudflare R2 + Supabase Postgres.

Prerequisites:
1. Copy .env.example to .env and fill in:
   - DATABASE_URL (Supabase Postgres connection string)
   - R2_BUCKET_NAME=biomind-docs
   - R2_ENDPOINT_URL
   - R2_ACCESS_KEY_ID
   - R2_SECRET_ACCESS_KEY
2. Run:
   .venv/bin/python scripts/ingest_sample_docs.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psycopg

from biomind.env import load_dotenv as _load_dotenv
from biomind.persistence import R2Config, R2Storage, build_r2_client
from biomind.rag.embeddings import BgeTextEmbedder
from biomind.rag.ingestion import ingest_file_to_rag
from biomind.rag.reranking import BgeReranker
from biomind.rag.retrieval import PostgresRAGStore


def main() -> None:
    _load_dotenv()

    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("Missing DATABASE_URL in environment or .env.")

    r2_config = R2Config.from_env()
    r2_storage = R2Storage(build_r2_client(r2_config), r2_config.bucket_name)
    embedder = BgeTextEmbedder()
    reranker = BgeReranker()

    pdf_paths = sorted(Path("data/research_docs").glob("*.pdf"))
    if not pdf_paths:
        raise SystemExit("No PDF files found in data/research_docs/.")

    with psycopg.connect(database_url) as conn:
        store = PostgresRAGStore(conn)
        for path in pdf_paths:
            result = ingest_file_to_rag(
                path,
                store=store,
                embedder=embedder,
                r2_storage=r2_storage,
                r2_prefix="research_docs",
            )
            print(
                f"{path.name}: doc_id={result.document_id}, "
                f"chunks={result.chunk_count}, skipped_duplicate={result.skipped_duplicate}"
            )

        sample_query = "What is next-generation sequencing used for in disease diagnosis?"
        response = store.hybrid_search(
            sample_query,
            embedder,
            reranker=reranker,
            final_top_k=3,
        )
        print(f"\nSample search (run_id={response.retrieval_run_id}, {response.duration_ms} ms):")
        for passage in response.passages:
            print(
                f"  #{passage.final_rank} {passage.source_key} p.{passage.page_start} "
                f"| rrf={passage.rrf_score:.4f} | rerank={passage.rerank_score:.4f}"
            )


if __name__ == "__main__":
    main()
