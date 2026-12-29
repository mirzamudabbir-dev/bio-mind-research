"""Idempotent job processor for the standalone Python queue-pull worker.

Handles two job types over Cloudflare Queues (NO Celery, NO Redis):
1. `research`          — runs the LangGraph workflow scoped to the user/project RAG docs.
2. `literature_ingest` — downloads PDF/XML/TXT/MD from R2, parses, chunks, embeds once,
                         and saves into Postgres/pgvector scoped to user/project.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Any, Callable, Literal

from biomind.agents import make_initial_state
from biomind.bioinformatics.errors import ExternalServiceError
from biomind.persistence.db import ThreadLocalConnection
from biomind.persistence.jobs import PostgresJobStore
from biomind.rag.chunking import chunk_document
from biomind.rag.parsing import UnsupportedDocumentError, parse_document_bytes

ProcessOutcome = Literal["completed", "duplicate_skipped", "cancelled_skipped", "retry", "failed", "dlq"]


@dataclass(frozen=True)
class ProcessResult:
    """Outcome of handling one pulled queue message."""

    job_id: str | None
    lease_id: str
    outcome: ProcessOutcome
    retry_delay_seconds: int = 10


def process_queue_message(
    *,
    lease_id: str,
    body: dict[str, Any],
    job_store: PostgresJobStore,
    graph_app: Any = None,
    graph_factory: Callable[[str | None, int | None], Any] | None = None,
    r2_storage: Any = None,
    rag_store: Any = None,
    embedder: Any = None,
    worker_id: str = "biomind-worker-1",
    lease_seconds: int = 600,
    heartbeat_interval_seconds: float = 120.0,
) -> ProcessResult:
    """Process one Cloudflare Queue message idempotently."""
    job_id = str(body.get("job_id") or "").strip()
    if not job_id:
        return ProcessResult(job_id=None, lease_id=lease_id, outcome="failed")

    claimed = job_store.claim_job(job_id, worker_id=worker_id, lease_seconds=lease_seconds)
    if claimed is None:
        return ProcessResult(job_id=job_id, lease_id=lease_id, outcome="duplicate_skipped")

    stop_heartbeat = threading.Event()
    heartbeat_thread: threading.Thread | None = None
    can_heartbeat = (
        hasattr(job_store, "renew_lease")
        and isinstance(getattr(job_store, "_conn", None), ThreadLocalConnection)
        and heartbeat_interval_seconds > 0
    )
    if can_heartbeat:
        def _heartbeat() -> None:
            while not stop_heartbeat.wait(heartbeat_interval_seconds):
                try:
                    renewed = job_store.renew_lease(
                        job_id, worker_id=worker_id, lease_seconds=lease_seconds
                    )
                    if not renewed:
                        break
                except Exception:
                    continue

        heartbeat_thread = threading.Thread(target=_heartbeat, daemon=True)
        heartbeat_thread.start()

    try:
        # --------------------------------------------------------------
        # Branch A: Async RAG document ingestion (R2 -> Parse -> Embed)
        # --------------------------------------------------------------
        if claimed.job_type == "literature_ingest":
            if r2_storage is None or rag_store is None or embedder is None:
                raise RuntimeError("Worker is missing R2 or RAG dependencies for ingestion.")

            ref = claimed.payload_ref
            object_key = str(ref.get("object_key") or "").strip()
            filename = str(ref.get("filename") or "").strip()
            if not object_key or not filename:
                raise ValueError("Ingest job is missing object_key or filename.")

            data = r2_storage.download_bytes(object_key)
            parsed = parse_document_bytes(data, filename=filename, source_key=filename)
            chunks = chunk_document(parsed)
            ingest_kwargs: dict[str, Any] = {
                "uploaded_file_id": ref.get("uploaded_file_id"),
                "user_id": claimed.user_id,
                "project_id": claimed.project_id,
                "is_shared_sample": False,
            }
            if ref.get("access_scope") == "shared_all":
                ingest_kwargs["access_scope"] = "shared_all"
            ingest_result = rag_store.ingest_document(
                parsed,
                chunks,
                embedder,
                **ingest_kwargs,
            )
            msg = (
                f"Document '{filename}' already indexed ({ingest_result.chunk_count} chunks)."
                if ingest_result.skipped_duplicate
                else f"Indexed '{filename}' into {ingest_result.chunk_count} searchable chunks."
            )
            completed = job_store.complete_simple_job(job_id=job_id, message=msg)
            return ProcessResult(
                job_id=job_id,
                lease_id=lease_id,
                outcome="cancelled_skipped" if completed is False else "completed",
            )

        # --------------------------------------------------------------
        # Branch B: Research workflow (LangGraph, scoped to user/project)
        # --------------------------------------------------------------
        active_graph = (
            graph_factory(claimed.user_id, claimed.project_id)
            if graph_factory is not None
            else graph_app
        )
        if active_graph is None:
            raise RuntimeError("Worker has no LangGraph runner configured.")

        res_id = claimed.research_id or claimed.payload_ref.get("research_id") or job_id
        state = make_initial_state(res_id, claimed.request_payload)
        result = active_graph.invoke(
            state,
            config={"configurable": {"thread_id": res_id}},
        )
        report = result.get("final_report") or {}
        verification_results = result.get("verification_results") or []

        report_r2_key: str | None = None
        if r2_storage is not None and report:
            try:
                archive_bytes = json.dumps(
                    {
                        "research_id": res_id,
                        "report": report,
                        "verification_results": verification_results,
                    },
                    indent=2,
                ).encode("utf-8")
                stored = r2_storage.upload_bytes(
                    archive_bytes,
                    filename=f"{res_id}.json",
                    prefix=f"reports/{res_id}",
                    content_type="application/json",
                )
                report_r2_key = stored.object_key
            except Exception:
                # Non-fatal: report still commits durably to PostgreSQL.
                report_r2_key = None

        if claimed.research_session_id is not None:
            completed = job_store.complete_research_job(
                job_id=job_id,
                research_session_id=claimed.research_session_id,
                report=report,
                verification_results=verification_results,
                report_r2_key=report_r2_key,
            )
            if completed is False:
                return ProcessResult(
                    job_id=job_id, lease_id=lease_id, outcome="cancelled_skipped"
                )
        return ProcessResult(job_id=job_id, lease_id=lease_id, outcome="completed")

    except (ValueError, UnsupportedDocumentError) as error:
        job_store.record_failure(
            job_id=job_id,
            error_message=str(error),
            error_category="validation_error",
            retryable=False,
            attempt_count=claimed.attempt_count,
            max_attempts=claimed.max_attempts,
            research_session_id=claimed.research_session_id,
        )
        return ProcessResult(job_id=job_id, lease_id=lease_id, outcome="failed")
    except ExternalServiceError as error:
        status = job_store.record_failure(
            job_id=job_id,
            error_message=str(error),
            error_category="external_service_error",
            retryable=error.retryable,
            attempt_count=claimed.attempt_count,
            max_attempts=claimed.max_attempts,
            research_session_id=claimed.research_session_id,
        )
        if status == "cancelled":
            return ProcessResult(job_id=job_id, lease_id=lease_id, outcome="cancelled_skipped")
        if status == "queued":
            delay = min(10 * (2 ** (claimed.attempt_count - 1)), 120)
            return ProcessResult(
                job_id=job_id, lease_id=lease_id, outcome="retry", retry_delay_seconds=delay
            )
        return ProcessResult(job_id=job_id, lease_id=lease_id, outcome="dlq" if status == "dlq" else "failed")
    except Exception as error:
        status = job_store.record_failure(
            job_id=job_id,
            error_message=f"{type(error).__name__}: {error}",
            error_category="unexpected_error",
            retryable=True,
            attempt_count=claimed.attempt_count,
            max_attempts=claimed.max_attempts,
            research_session_id=claimed.research_session_id,
        )
        if status == "cancelled":
            return ProcessResult(job_id=job_id, lease_id=lease_id, outcome="cancelled_skipped")
        if status == "queued":
            delay = min(15 * (2 ** (claimed.attempt_count - 1)), 180)
            return ProcessResult(
                job_id=job_id, lease_id=lease_id, outcome="retry", retry_delay_seconds=delay
            )
        return ProcessResult(job_id=job_id, lease_id=lease_id, outcome="dlq" if status == "dlq" else "failed")
    finally:
        stop_heartbeat.set()
        if heartbeat_thread is not None:
            heartbeat_thread.join(timeout=1.0)
