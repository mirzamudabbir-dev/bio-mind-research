"""PostgreSQL job, session, event, and report store (NO Redis, NO Celery).

Guarantees at-least-once safety for Cloudflare Queues:
- job_id is the idempotency key.
- claim_job() uses atomic SQL transitions so two workers or duplicate messages
  never execute a completed/running job twice.
- Expired leases can be reclaimed cleanly after a worker restart/crash.
- save_report() enforces one canonical report row per research session.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class CreatedResearchJob:
    """Identifiers returned immediately when a research job is queued."""

    research_id: str
    research_session_id: int
    job_id: str
    status: str


@dataclass(frozen=True)
class ClaimedJob:
    """Job record atomically leased by a Python pull worker."""

    job_id: str
    research_session_id: int | None
    research_id: str | None
    job_type: str
    attempt_count: int
    max_attempts: int
    payload_ref: dict[str, Any]
    request_payload: dict[str, Any]
    user_id: str | None = None
    project_id: int | None = None


class PostgresJobStore:
    """Idempotent Postgres persistence for BioMind's async research jobs."""

    def __init__(self, connection: Any) -> None:
        self._conn = connection

    def create_research_job(
        self,
        *,
        input_type: str,
        research_question: str,
        request_payload: Mapping[str, Any],
        organism: str | None = None,
        genome_assembly: str | None = None,
        user_id: str | None = None,
        project_id: int | None = None,
        research_id: str | None = None,
        job_id: str | None = None,
        max_attempts: int = 3,
    ) -> CreatedResearchJob:
        """Create a research_sessions row, research_jobs row, and initial queued event."""
        res_id = research_id or f"BIO-{uuid.uuid4().hex[:12].upper()}"
        j_id = job_id or f"JOB-{uuid.uuid4().hex[:16].upper()}"
        payload_ref = {
            "research_id": res_id,
            "job_id": j_id,
            "input_type": input_type,
            "user_id": user_id,
            "project_id": project_id,
        }

        with self._conn.cursor() as cur:
            cur.execute(
                """
                insert into public.research_sessions (
                    research_id, input_type, research_question, organism,
                    genome_assembly, user_id, project_id, request_payload, status
                )
                values (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, 'queued')
                returning id;
                """,
                (
                    res_id,
                    input_type,
                    research_question,
                    organism,
                    genome_assembly,
                    user_id,
                    project_id,
                    json.dumps(dict(request_payload)),
                ),
            )
            session_id = int(cur.fetchone()[0])

            cur.execute(
                """
                insert into public.research_jobs (
                    job_id, research_session_id, job_type, status, payload_ref, max_attempts
                )
                values (%s, %s, 'research', 'queued', %s::jsonb, %s);
                """,
                (j_id, session_id, json.dumps(payload_ref), max_attempts),
            )
            cur.execute(
                """
                insert into public.job_events (job_id, event_type, stage, message)
                values (%s, 'queued', 'api', 'Research job accepted and queued.');
                """,
                (j_id,),
            )
        self._conn.commit()
        return CreatedResearchJob(
            research_id=res_id,
            research_session_id=session_id,
            job_id=j_id,
            status="queued",
        )

    def claim_job(
        self,
        job_id: str,
        *,
        worker_id: str,
        lease_seconds: int = 300,
    ) -> ClaimedJob | None:
        """Atomically claim a queued job or expired running lease.

        Returns None when the job is already completed, cancelled, DLQ, or actively
        leased by another worker (safe for duplicate Cloudflare Queue deliveries).
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                update public.research_jobs
                set status = 'running',
                    worker_id = %s,
                    attempt_count = attempt_count + 1,
                    lease_expires_at = now() + make_interval(secs => %s),
                    updated_at = now()
                where job_id = %s
                  and attempt_count < max_attempts
                  and (
                      status = 'queued'
                      or (status = 'running' and (lease_expires_at is null or lease_expires_at < now()))
                  )
                  and (
                      research_session_id is null
                      or not exists (
                          select 1 from public.research_sessions rs
                          where rs.id = research_session_id and rs.status = 'cancelled'
                      )
                  )
                returning job_id, research_session_id, job_type, attempt_count, max_attempts, payload_ref;
                """,
                (worker_id, lease_seconds, job_id),
            )
            row = cur.fetchone()
            if row is None:
                self._conn.commit()
                return None

            session_id = int(row[1]) if row[1] is not None else None
            res_id: str | None = None
            req_payload: dict[str, Any] = {}
            if session_id is not None:
                cur.execute(
                    "update public.research_sessions set status = 'running', updated_at = now() where id = %s returning research_id, request_payload;",
                    (session_id,),
                )
                srow = cur.fetchone()
                if srow is not None:
                    res_id = str(srow[0])
                    req_payload = srow[1] if isinstance(srow[1], dict) else json.loads(srow[1] or "{}")

            cur.execute(
                """
                insert into public.job_events (job_id, event_type, stage, message, metadata)
                values (%s, 'claimed', 'worker', %s, %s::jsonb);
                """,
                (
                    job_id,
                    f"Job claimed by worker {worker_id} (attempt {row[3]}).",
                    json.dumps({"worker_id": worker_id, "attempt": int(row[3])}),
                ),
            )
        self._conn.commit()
        payload_ref = row[5] if isinstance(row[5], dict) else json.loads(row[5] or "{}")
        return ClaimedJob(
            job_id=str(row[0]),
            research_session_id=session_id,
            research_id=res_id,
            job_type=str(row[2]),
            attempt_count=int(row[3]),
            max_attempts=int(row[4]),
            payload_ref=payload_ref,
            request_payload=req_payload,
            user_id=payload_ref.get("user_id"),
            project_id=int(payload_ref["project_id"]) if payload_ref.get("project_id") is not None else None,
        )

    def create_ingest_job(
        self,
        *,
        uploaded_file_id: int,
        object_key: str,
        filename: str,
        content_type: str,
        checksum_sha256: str,
        user_id: str | None = None,
        project_id: int | None = None,
        access_scope: str | None = None,
        max_attempts: int = 3,
    ) -> str:
        """Create a literature_ingest job row for an uploaded PDF/XML/TXT/MD file."""
        j_id = f"ING-{uuid.uuid4().hex[:16].upper()}"
        resolved_scope = access_scope or ("projects" if project_id is not None else "personal")
        payload_ref = {
            "job_id": j_id,
            "job_type": "literature_ingest",
            "uploaded_file_id": uploaded_file_id,
            "object_key": object_key,
            "filename": filename,
            "content_type": content_type,
            "checksum_sha256": checksum_sha256,
            "user_id": user_id,
            "project_id": project_id,
            "access_scope": resolved_scope,
        }
        with self._conn.cursor() as cur:
            cur.execute(
                """
                insert into public.research_jobs (
                    job_id, research_session_id, job_type, status, payload_ref, max_attempts
                )
                values (%s, null, 'literature_ingest', 'queued', %s::jsonb, %s);
                """,
                (j_id, json.dumps(payload_ref), max_attempts),
            )
            cur.execute(
                """
                insert into public.job_events (job_id, event_type, stage, message)
                values (%s, 'queued', 'api', %s);
                """,
                (j_id, f"Document '{filename}' uploaded to R2 and queued for indexing."),
            )
        self._conn.commit()
        return j_id

    def renew_lease(self, job_id: str, *, worker_id: str, lease_seconds: int = 600) -> bool:
        """Extend the lease for an actively running job owned by worker_id."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                update public.research_jobs
                set lease_expires_at = now() + make_interval(secs => %s),
                    updated_at = now()
                where job_id = %s
                  and status = 'running'
                  and worker_id = %s;
                """,
                (lease_seconds, job_id, worker_id),
            )
            renewed = cur.rowcount > 0
        self._conn.commit()
        return renewed

    def complete_simple_job(self, *, job_id: str, message: str = "Job completed.") -> bool:
        """Mark a non-research job (such as literature_ingest) completed if still running."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                update public.research_jobs
                set status = 'completed',
                    lease_expires_at = null,
                    error_category = null,
                    last_error = null,
                    completed_at = now(),
                    updated_at = now()
                where job_id = %s
                  and status = 'running';
                """,
                (job_id,),
            )
            updated = cur.rowcount > 0
            if updated:
                cur.execute(
                    """
                    insert into public.job_events (job_id, event_type, stage, message)
                    values (%s, 'completed', 'worker', %s);
                    """,
                    (job_id, message),
                )
        self._conn.commit()
        return updated

    def get_job_status(self, job_id: str) -> dict[str, Any] | None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select job_id, job_type, status, attempt_count, last_error, payload_ref, created_at, updated_at
                from public.research_jobs
                where job_id = %s;
                """,
                (job_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        ref = row[5] if isinstance(row[5], dict) else json.loads(row[5] or "{}")
        return {
            "job_id": row[0],
            "job_type": row[1],
            "status": row[2],
            "attempt_count": int(row[3]),
            "last_error": row[4],
            "filename": ref.get("filename"),
            "project_id": ref.get("project_id"),
            "created_at": str(row[6]),
            "updated_at": str(row[7]),
        }

    def complete_research_job(
        self,
        *,
        job_id: str,
        research_session_id: int,
        report: Mapping[str, Any],
        verification_results: list[Mapping[str, Any]] | None = None,
        report_r2_key: str | None = None,
    ) -> bool:
        """Persist one canonical report and mark job + session completed atomically.

        Guards against overwriting jobs that were cancelled while running.
        Returns True if the job transitioned from running -> completed.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                update public.research_jobs
                set status = 'completed',
                    lease_expires_at = null,
                    error_category = null,
                    last_error = null,
                    completed_at = now(),
                    updated_at = now()
                where job_id = %s
                  and status = 'running';
                """,
                (job_id,),
            )
            if cur.rowcount == 0:
                # Job was cancelled (or already completed) while in flight; do not overwrite.
                self._conn.commit()
                return False

            cur.execute(
                """
                insert into public.research_reports (
                    research_session_id, report_version, verification_passed,
                    is_partial, report_content, report_r2_key
                )
                values (%s, 1, %s, %s, %s::jsonb, %s)
                on conflict (research_session_id)
                do update set
                    verification_passed = excluded.verification_passed,
                    is_partial = excluded.is_partial,
                    report_content = excluded.report_content,
                    report_r2_key = coalesce(excluded.report_r2_key, public.research_reports.report_r2_key),
                    updated_at = now();
                """,
                (
                    research_session_id,
                    bool(report.get("verification_passed", False)),
                    bool(report.get("is_partial", False)),
                    json.dumps(dict(report)),
                    report_r2_key,
                ),
            )
            for check in verification_results or []:
                cur.execute(
                    """
                    insert into public.verification_results (
                        research_session_id, check_name, passed, severity, message
                    )
                    values (%s, %s, %s, %s, %s);
                    """,
                    (
                        research_session_id,
                        str(check.get("check_name", "unknown")),
                        bool(check.get("passed", False)),
                        str(check.get("severity", "warning")),
                        str(check.get("message", "")),
                    ),
                )
            cur.execute(
                """
                update public.research_sessions
                set status = 'completed', updated_at = now()
                where id = %s
                  and status in ('queued', 'running');
                """,
                (research_session_id,),
            )
            cur.execute(
                """
                insert into public.job_events (job_id, event_type, stage, message)
                values (%s, 'completed', 'worker', 'Research report saved durably.');
                """,
                (job_id,),
            )
        self._conn.commit()
        return True

    def record_failure(
        self,
        *,
        job_id: str,
        error_message: str,
        error_category: str,
        retryable: bool,
        attempt_count: int,
        max_attempts: int,
        research_session_id: int | None = None,
    ) -> str:
        """Mark a job queued (for retry), failed (permanent), or dlq (retries exhausted).

        Guards against overwriting already cancelled or completed jobs.
        """
        if retryable and attempt_count < max_attempts:
            next_status = "queued"
        elif retryable:
            next_status = "dlq"
        else:
            next_status = "failed"

        with self._conn.cursor() as cur:
            cur.execute(
                """
                update public.research_jobs
                set status = %s,
                    lease_expires_at = null,
                    error_category = %s,
                    last_error = %s,
                    updated_at = now()
                where job_id = %s
                  and status in ('queued', 'running');
                """,
                (next_status, error_category, error_message[:1000], job_id),
            )
            if cur.rowcount == 0:
                self._conn.commit()
                return "cancelled"
            if research_session_id is not None and next_status in {"failed", "dlq"}:
                cur.execute(
                    """
                    update public.research_sessions
                    set status = 'failed', updated_at = now()
                    where id = %s
                      and status in ('queued', 'running');
                    """,
                    (research_session_id,),
                )
            cur.execute(
                """
                insert into public.job_events (job_id, event_type, stage, message, metadata)
                values (%s, %s, 'worker', %s, %s::jsonb);
                """,
                (
                    job_id,
                    next_status,
                    error_message[:500],
                    json.dumps({"category": error_category, "retryable": retryable}),
                ),
            )
        self._conn.commit()
        return next_status

    def get_research_status(self, research_id: str) -> dict[str, Any] | None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select s.research_id, s.input_type, s.research_question, s.status,
                       s.created_at, s.updated_at, j.job_id, j.status, j.attempt_count, j.last_error
                from public.research_sessions s
                left join public.research_jobs j on j.research_session_id = s.id
                where s.research_id = %s
                order by j.id desc
                limit 1;
                """,
                (research_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return {
            "research_id": row[0],
            "input_type": row[1],
            "research_question": row[2],
            "status": row[3],
            "created_at": str(row[4]),
            "updated_at": str(row[5]),
            "job_id": row[6],
            "job_status": row[7],
            "attempt_count": row[8],
            "last_error": row[9],
        }

    def get_research_events(self, research_id: str) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select e.event_type, e.stage, e.message, e.metadata, e.created_at
                from public.job_events e
                join public.research_jobs j on j.job_id = e.job_id
                join public.research_sessions s on s.id = j.research_session_id
                where s.research_id = %s
                order by e.id asc;
                """,
                (research_id,),
            )
            rows = cur.fetchall()
        return [
            {
                "event_type": r[0],
                "stage": r[1],
                "message": r[2],
                "metadata": r[3] if isinstance(r[3], dict) else json.loads(r[3] or "{}"),
                "created_at": str(r[4]),
            }
            for r in rows
        ]

    def get_research_report(self, research_id: str) -> dict[str, Any] | None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select r.report_content, r.report_version, r.verification_passed,
                       r.is_partial, r.report_r2_key, r.updated_at
                from public.research_reports r
                join public.research_sessions s on s.id = r.research_session_id
                where s.research_id = %s;
                """,
                (research_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        content = row[0] if isinstance(row[0], dict) else json.loads(row[0] or "{}")
        return {
            "report_version": int(row[1]),
            "verification_passed": bool(row[2]),
            "is_partial": bool(row[3]),
            "report_r2_key": row[4],
            "updated_at": str(row[5]),
            "report": content,
        }

    def cancel_research(self, research_id: str) -> bool:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                update public.research_sessions
                set status = 'cancelled', updated_at = now()
                where research_id = %s and status in ('queued', 'running')
                returning id;
                """,
                (research_id,),
            )
            srow = cur.fetchone()
            if srow is None:
                self._conn.commit()
                return False
            cur.execute(
                """
                update public.research_jobs
                set status = 'cancelled', lease_expires_at = null, updated_at = now()
                where research_session_id = %s and status in ('queued', 'running')
                returning job_id;
                """,
                (int(srow[0]),),
            )
            for jrow in cur.fetchall():
                cur.execute(
                    """
                    insert into public.job_events (job_id, event_type, stage, message)
                    values (%s, 'cancelled', 'api', 'Cancellation requested by user.');
                    """,
                    (str(jrow[0]),),
                )
        self._conn.commit()
        return True
