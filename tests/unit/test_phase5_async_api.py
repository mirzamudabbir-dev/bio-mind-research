"""Offline unit tests for Phase 5: FastAPI, PostgresJobStore, and Python pull worker."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from apps.api.app.main import create_app
from apps.worker.app.job_runner import process_queue_message
from apps.worker.app.queue_consumer import (
    CloudflareQueueConfig,
    CloudflareQueuePullClient,
)
from biomind.bioinformatics.errors import ExternalServiceTimeoutError
from biomind.persistence.jobs import CreatedResearchJob, PostgresJobStore


class _FakeJobStore:
    """In-memory stand-in testing idempotency, retries, DLQ, and duplicate deliveries."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self.jobs: dict[str, dict[str, Any]] = {}
        self.events: dict[str, list[dict[str, Any]]] = {}
        self.reports: dict[int, dict[str, Any]] = {}
        self._next_sid = 1

    def create_research_job(self, *, input_type, research_question, request_payload, organism=None, genome_assembly=None, max_attempts=3) -> CreatedResearchJob:
        sid = self._next_sid
        self._next_sid += 1
        rid = f"BIO-{sid:04d}"
        jid = f"JOB-{sid:04d}"
        self.sessions[rid] = {
            "id": sid,
            "research_id": rid,
            "input_type": input_type,
            "research_question": research_question,
            "status": "queued",
            "request_payload": dict(request_payload),
        }
        self.jobs[jid] = {
            "job_id": jid,
            "research_session_id": sid,
            "research_id": rid,
            "job_type": "research",
            "status": "queued",
            "attempt_count": 0,
            "max_attempts": max_attempts,
            "payload_ref": {"job_id": jid, "research_id": rid},
            "last_error": None,
        }
        self.events[rid] = [{"event_type": "queued", "stage": "api", "message": "Queued."}]
        return CreatedResearchJob(rid, sid, jid, "queued")

    def claim_job(self, job_id: str, *, worker_id: str, lease_seconds: int = 300):
        job = self.jobs.get(job_id)
        if job is None or job["status"] != "queued":
            return None
        job["status"] = "running"
        job["attempt_count"] += 1
        session = self.sessions[job["research_id"]]
        session["status"] = "running"
        from biomind.persistence.jobs import ClaimedJob

        return ClaimedJob(
            job_id=job_id,
            research_session_id=job["research_session_id"],
            research_id=job["research_id"],
            job_type=job["job_type"],
            attempt_count=job["attempt_count"],
            max_attempts=job["max_attempts"],
            payload_ref=job["payload_ref"],
            request_payload=session["request_payload"],
        )

    def complete_research_job(self, *, job_id, research_session_id, report, verification_results=None, report_r2_key=None) -> None:
        self.reports[research_session_id] = {
            "report_version": 1,
            "verification_passed": bool(report.get("verification_passed", False)),
            "is_partial": bool(report.get("is_partial", False)),
            "report_r2_key": report_r2_key,
            "report": dict(report),
        }
        job = self.jobs[job_id]
        job["status"] = "completed"
        self.sessions[job["research_id"]]["status"] = "completed"

    def record_failure(self, *, job_id, error_message, error_category, retryable, attempt_count, max_attempts, research_session_id=None) -> str:
        if retryable and attempt_count < max_attempts:
            nxt = "queued"
        elif retryable:
            nxt = "dlq"
        else:
            nxt = "failed"
        job = self.jobs[job_id]
        job["status"] = nxt
        job["last_error"] = error_message
        if nxt in {"failed", "dlq"}:
            self.sessions[job["research_id"]]["status"] = "failed"
        return nxt

    def get_research_status(self, research_id: str):
        s = self.sessions.get(research_id)
        if not s:
            return None
        return {"research_id": research_id, "status": s["status"], "input_type": s["input_type"]}

    def get_research_events(self, research_id: str):
        return list(self.events.get(research_id, []))

    def get_research_report(self, research_id: str):
        s = self.sessions.get(research_id)
        if not s:
            return None
        return self.reports.get(s["id"])

    def cancel_research(self, research_id: str) -> bool:
        s = self.sessions.get(research_id)
        if not s or s["status"] not in {"queued", "running"}:
            return False
        s["status"] = "cancelled"
        return True


class _FakeGraph:
    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self.calls = 0
        self.fail_with = fail_with

    def invoke(self, state, config=None):
        self.calls += 1
        if self.fail_with is not None:
            raise self.fail_with
        return {
            "final_report": {
                "research_id": state["research_id"],
                "verification_passed": True,
                "is_partial": False,
                "interpretation": "Done.",
            },
            "verification_results": [],
        }


@dataclass
class _FakeHttpResponse:
    payload: dict[str, Any]

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self.payload


def test_fastapi_submit_status_report_and_validation() -> None:
    store = _FakeJobStore()
    published: list[dict[str, Any]] = []
    client = TestClient(create_app(job_store=store, queue_publisher=published.append))

    assert client.get("/health").json() == {"status": "ok"}
    models = client.get("/api/v1/models").json()
    assert models["models"]["dna"]["output_dim"] == 768
    assert models["models"]["embeddings"]["output_dim"] == 384

    # Missing genome_assembly on coordinate variant -> 422
    bad = client.post(
        "/api/v1/research",
        json={
            "input_type": "variant",
            "variant": {
                "representation": "genomic",
                "organism": "Homo sapiens",
                "chromosome": "17",
                "position": 7674220,
                "reference_allele": "C",
                "alternate_allele": "T",
            },
            "research_question": "Bad request.",
        },
    )
    assert bad.status_code == 422

    ok = client.post(
        "/api/v1/research",
        json={
            "input_type": "sequence",
            "sequence": "ATGGAGGAGCCGCAGTCAGA",
            "research_question": "Analyze this snippet.",
        },
    )
    assert ok.status_code == 202
    data = ok.json()
    assert data["queue_published"] is True
    assert published[0]["job_id"] == data["job_id"]
    assert "sequence" not in published[0]  # ID-only message!

    # Report not ready yet -> 409
    assert client.get(f"/api/v1/research/{data['research_id']}/report").status_code == 409
    assert client.get(f"/api/v1/research/{data['research_id']}").json()["status"] == "queued"
    assert client.post(f"/api/v1/research/{data['research_id']}/cancel").status_code == 200


def test_worker_handles_duplicate_delivery_retry_and_dlq() -> None:
    store = _FakeJobStore()
    created = store.create_research_job(
        input_type="sequence",
        research_question="Test idempotency.",
        request_payload={"input_type": "sequence", "sequence": "ATGC", "research_question": "q"},
        max_attempts=2,
    )
    graph = _FakeGraph()

    first = process_queue_message(
        lease_id="lease-1",
        body={"job_id": created.job_id},
        job_store=store,  # type: ignore[arg-type]
        graph_app=graph,
    )
    dup = process_queue_message(
        lease_id="lease-2",
        body={"job_id": created.job_id},
        job_store=store,  # type: ignore[arg-type]
        graph_app=graph,
    )
    assert first.outcome == "completed"
    assert dup.outcome == "duplicate_skipped"
    assert graph.calls == 1  # Executed only ONCE!

    # Retryable external timeout -> retry first, then DLQ after max_attempts
    created2 = store.create_research_job(
        input_type="variant",
        research_question="Test retry.",
        request_payload={"input_type": "variant"},
        max_attempts=2,
    )
    flaky = _FakeGraph(fail_with=ExternalServiceTimeoutError("Ensembl", "timed out"))
    r1 = process_queue_message(lease_id="l1", body={"job_id": created2.job_id}, job_store=store, graph_app=flaky)  # type: ignore[arg-type]
    r2 = process_queue_message(lease_id="l2", body={"job_id": created2.job_id}, job_store=store, graph_app=flaky)  # type: ignore[arg-type]
    assert r1.outcome == "retry"
    assert r2.outcome == "dlq"


def test_cloudflare_pull_client_request_shapes() -> None:
    seen: list[tuple[str, dict[str, Any]]] = []

    def fake_post(url, headers, json, timeout):
        seen.append((url, json))
        if url.endswith("/messages/pull"):
            return _FakeHttpResponse(
                {
                    "result": {
                        "messages": [
                            # Cloudflare HTTP pull returns JSON string bodies in production
                            {"lease_id": "abc", "body": '{"job_id": "JOB-1"}', "attempts": 1}
                        ]
                    }
                }
            )
        return _FakeHttpResponse({"success": True})

    cfg = CloudflareQueueConfig(account_id="acct1", queue_id="q1", api_token="tok")
    client = CloudflareQueuePullClient(cfg, http_post=fake_post)
    client.push({"job_id": "JOB-1", "research_id": "BIO-1"})
    msgs = client.pull(batch_size=2, visibility_timeout_ms=60_000)
    assert len(msgs) == 1 and msgs[0].body["job_id"] == "JOB-1"
    client.ack_and_retry(ack_lease_ids=["abc"], retries=[("def", 15)])

    assert seen[0][0].endswith("/accounts/acct1/queues/q1/messages")
    assert seen[0][1] == {"body": {"job_id": "JOB-1", "research_id": "BIO-1"}, "content_type": "json"}
    assert seen[1][0].endswith("/accounts/acct1/queues/q1/messages/pull")
    assert seen[2][0].endswith("/accounts/acct1/queues/q1/messages/ack")
    assert seen[2][1] == {"acks": [{"lease_id": "abc"}], "retries": [{"lease_id": "def", "delay_seconds": 15}]}


def test_no_redis_or_celery_anywhere_in_apps_or_worker() -> None:
    for root in ("apps", "biomind", "cloudflare"):
        for path in Path(root).rglob("*"):
            if path.suffix in {".py", ".ts", ".jsonc"}:
                text = path.read_text(encoding="utf-8").lower()
                assert "import redis" not in text, f"Forbidden Redis in {path}"
                assert "from redis" not in text, f"Forbidden Redis in {path}"
                assert "import celery" not in text, f"Forbidden Celery in {path}"
                assert "from celery" not in text, f"Forbidden Celery in {path}"
